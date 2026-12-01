"""Position review, approval, execution and close-out workflow."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone

from portal.models import (Category, Demand, DemandItem, Execution, History, ItemStatus,
                            Reservation, Revision, Role, ResourcePool, User)
from .domain import aggregate_status
from .costing import has_deficit
from .submission import (CATEGORIES, OPERATIONS, RESOURCES, assess_shared_pools,
                         current_tariff, profile_for, validate_item)

STAGE = {Role.OWNER: ItemStatus.REVIEW, Role.APPROVER: ItemStatus.APPROVAL,
         Role.INITIATOR: ItemStatus.REVISION}
DECISIONS = {'agree': (ItemStatus.APPROVAL, 'Согласование'),
             'return': (ItemStatus.REVISION, 'Возврат на доработку'),
             'reject': (ItemStatus.REJECTED, 'Отклонение')}
EXECUTION_STATES = (ItemStatus.APPROVED, ItemStatus.EXECUTING, ItemStatus.DONE)


class WorkflowError(Exception):
    def __init__(self, message, status=422, fields=None):
        self.status = status
        self.fields = fields or {}
        super().__init__(message)


def is_assigned(item, demand, user):
    if user.role == Role.INITIATOR:
        return demand.initiator_id == user.pk
    assigned = {Role.OWNER: item.owner_id, Role.APPROVER: item.approver_id,
                Role.EXECUTOR: item.executor_id}
    return assigned.get(user.role) == user.pk and demand.initiator_id != user.pk


def initial_fields(item):
    revision = item.current_revision
    if not revision:
        return {}
    fields = {'reason':revision.justification, 'name':revision.requested_name,
              'recipients':revision.recipients, 'quantity':revision.quantity,
              'quarter':revision.quarter, 'pool':item.pool_id,
              'operation':next((k for k,v in OPERATIONS.items() if v == revision.operation),''),
              'tariff':revision.validation_details.get('tariff_choice','auto'),
              'start':revision.start_date, 'end':revision.end_date}
    fields.update({r:getattr(revision,r) for r in RESOURCES})
    return fields


def revision_changes(item):
    """Compare only facts actually stored on consecutive revisions."""
    current = item.current_revision
    if current.number < 2:
        return []
    previous = item.revisions.filter(number=current.number - 1).first()
    if not previous:
        return []
    fields = [('justification', 'Обоснование')]
    if item.category == Category.VM:
        fields += [('vcpu','vCPU'), ('ram','RAM, ГБ'), ('hdd','HDD, ГБ'),
                   ('start_date','Начало проекта'), ('end_date','Окончание проекта')]
    else:
        fields += [('requested_name','Наименование'), ('quantity','Количество'),
                   ('recipients','Получатели'), ('quarter','Квартал'), ('operation','Операция')]
    pairs = [(label, getattr(previous,key), getattr(current,key)) for key,label in fields]
    if item.category == Category.VM:
        pairs.append(('Пул',previous.validation_details.get('pool_name'),
                      current.validation_details.get('pool_name')))
        choices = {'auto':'По действующему тарифу','unknown':'Требует сверки'}
        pairs.append(('Режим расчёта',choices.get(previous.validation_details.get('tariff_choice')),
                      choices.get(current.validation_details.get('tariff_choice'))))
    return [(label, before, after) for label,before,after in pairs if before != after]


def resubmit(item, actor, data):
    category = next(k for k,v in CATEGORIES.items() if v == item.category)
    if data.get('category', category) != category:
        raise WorkflowError('При доработке категория позиции сохраняется.')
    row = data.dict()
    row['category'] = category
    tariff, issue = current_tariff()
    errors, result = validate_item(row, actor, tariff, issue, profile_for(actor))
    if errors:
        raise WorkflowError('Исправьте поля позиции.', fields=errors)
    _, pool, route, values = result
    if pool:
        companions = DemandItem.objects.filter(demand_id=item.demand_id, pool=pool,
            status__in=[ItemStatus.REVIEW,ItemStatus.REVISION,ItemStatus.APPROVAL]
        ).exclude(pk=item.pk).select_related('current_revision')
        checked = [result]
        for other in companions:
            if other.current_revision:
                current = {r:getattr(other.current_revision,r) or 0 for r in RESOURCES}
                current['validation_details'] = {'warnings':[]}
                checked.append((Category.VM,pool,None,current))
        assess_shared_pools(checked)
    item.current_revision = Revision.objects.create(item=item,
        number=item.current_revision.number+1, **values)
    item.pool = pool
    item.owner_id, item.approver_id, item.executor_id = route.owner_id, route.approver_id, route.executor_id
    item.over_capacity = has_deficit(values)


def _record_history(item, actor, action, previous, target, comment=''):
    revision = item.approved_revision or item.current_revision
    History.objects.create(item=item, revision=revision, user=actor, role=actor.role,
                           action=action, from_status=previous, to_status=target, comment=comment)


def _approve_vm(item, revision):
    """Create one reservation after locking and rechecking the live pool balance."""
    if not item.pool_id:
        raise WorkflowError('Для позиции виртуализации не назначен пул ресурсов.')
    if Reservation.objects.filter(item=item).exists():
        raise WorkflowError('Для позиции уже существует резерв. Обратитесь к владельцу стенда.', 409)
    pool = get_object_or_404(ResourcePool.objects.select_for_update(), pk=item.pool_id)
    requested = {key: getattr(revision, key) for key in RESOURCES}
    for key, amount in requested.items():
        if amount is None:
            raise WorkflowError(f'В редакции не указано значение {key}.')
        total = getattr(pool, f'total_{key}')
        if amount > 0 and total is None:
            raise WorkflowError(f'Нельзя утвердить ВМ: остаток {key} не проверен. Сначала подтвердите ёмкость пула.')
        if total is None:
            continue
        free = total - getattr(pool, f'used_{key}') - getattr(pool, f'reserved_{key}')
        if amount > free:
            raise WorkflowError(f'Недостаточно свободного ресурса {key}: запрошено {amount}, доступно {max(0, free)}. Резерв не создан.')
    for key, amount in requested.items():
        setattr(pool, f'reserved_{key}', getattr(pool, f'reserved_{key}') + amount)
    pool.save(update_fields=[f'reserved_{key}' for key in RESOURCES] + ['updated_at'])
    Reservation.objects.create(item=item, pool=pool, revision=revision,
        vcpu=requested['vcpu'], ram=requested['ram'], hdd=requested['hdd'], status='Зарезервировано')


def _ensure_approval_ready(item, revision):
    """Block only unresolved checks that make approval unsafe."""
    if item.category == Category.VM:
        if revision.validation_details.get('tariff_choice') == 'unknown':
            raise WorkflowError('Нельзя утвердить ВМ до сверки тарифа и расчёта стоимости.')
        if not revision.tariff_id or revision.estimated_cost is None:
            raise WorkflowError('Нельзя утвердить ВМ: месячная оценка стоимости не подтверждена.')
    else:
        if not revision.catalog_item_id:
            raise WorkflowError('Нельзя утвердить позицию без однозначного соответствия каталогу.')
        if revision.catalog_item.in_registry is not True:
            raise WorkflowError('Нельзя утвердить позицию: принадлежность к обязательному реестру не подтверждена.')


def _positive_integer(data, key, label, minimum=0):
    raw = data.get(key, '')
    raw = str(raw).strip() if type(raw) in (str, int) else ''
    if not re.fullmatch(r'\d{1,10}', raw):
        raise WorkflowError(f'{label}: укажите целое число от {minimum}.', fields={key: 'Некорректное целое число.'})
    value = int(raw)
    if value < minimum or value > 2147483647:
        raise WorkflowError(f'{label}: укажите целое число от {minimum}.', fields={key: 'Значение вне допустимого диапазона.'})
    return value


def _optional_cost(data):
    raw = str(data.get('actual_cost', '')).strip().replace(',', '.')
    if not raw:
        return None
    try:
        value = Decimal(raw).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise WorkflowError('Фактическая стоимость должна быть числом.', fields={'actual_cost':'Введите сумму в рублях.'})
    if not value.is_finite() or value < 0 or value > Decimal('999999999999.99'):
        raise WorkflowError('Фактическая стоимость вне допустимого диапазона.', fields={'actual_cost':'Проверьте сумму.'})
    return value


def _execution_deviation(item, execution, revision):
    if item.category == Category.VM:
        quantity_changed = any(getattr(execution, f'actual_{key}') != getattr(revision, key)
                               for key in RESOURCES)
    else:
        quantity_changed = execution.actual_quantity != revision.quantity
    cost_changed = (execution.actual_cost is not None and revision.estimated_cost is not None
                    and execution.actual_cost != revision.estimated_cost)
    return quantity_changed or cost_changed


def _save_actuals(item, execution, revision, actor, data):
    errors = {}
    if item.category == Category.VM:
        actual = {}
        for key, label in [('vcpu','vCPU'),('ram','RAM, ГБ'),('hdd','HDD, ГБ')]:
            try:
                actual[key] = _positive_integer(data, f'actual_{key}', label)
            except WorkflowError as exc:
                errors[f'actual_{key}'] = exc.fields.get(f'actual_{key}', str(exc))
        if not errors and not any(actual.values()):
            errors['actual_vcpu'] = 'Фактический объём должен содержать хотя бы один ресурс больше нуля.'
        if not errors:
            for key, value in actual.items():
                approved = getattr(revision, key)
                if approved is None or value > approved:
                    errors[f'actual_{key}'] = 'Фактический объём не может превышать утверждённый. Верните позицию на корректировку и повторное утверждение.'
        for key, value in actual.items():
            setattr(execution, f'actual_{key}', value)
    else:
        try:
            execution.actual_quantity = _positive_integer(data, 'actual_quantity', 'Фактическое количество', 1)
        except WorkflowError as exc:
            errors['actual_quantity'] = exc.fields.get('actual_quantity', str(exc))
    try:
        execution.actual_cost = _optional_cost(data)
    except WorkflowError as exc:
        errors.update(exc.fields)
    execution.comment = str(data.get('comment', '')).strip()
    if len(execution.comment) > 2000:
        errors['comment'] = 'Комментарий должен быть не длиннее 2000 символов.'
    elif not execution.comment:
        errors['comment'] = 'Добавьте комментарий о выполнении.'
    if errors:
        raise WorkflowError('Проверьте фактические данные.', fields=errors)

    deviated = _execution_deviation(item, execution, revision)
    execution.deviation_reason = str(data.get('deviation_reason', '')).strip()
    if deviated and not execution.deviation_reason:
        raise WorkflowError('Укажите причину отклонения от утверждённого плана.',
                            fields={'deviation_reason':'Обязательно при отличии факта от плана.'})
    if len(execution.deviation_reason) > 2000:
        raise WorkflowError('Сократите причину отклонения до 2000 символов.', fields={'deviation_reason':'Слишком длинное значение.'})
    execution.executed_at = timezone.now()
    execution.save()


def _assert_vm_reservation_matches(item, reservation):
    """Ensure the active reservation belongs to the exact approved VM revision."""
    revision = item.approved_revision
    if (not reservation or reservation.status != 'Зарезервировано'
            or not revision or reservation.revision_id != revision.pk
            or reservation.pool_id != item.pool_id):
        raise WorkflowError('Для утверждённой редакции ВМ нет действующего резерва. Передача в работу заблокирована.', 409)
    expected = {'vcpu': revision.vcpu, 'ram': revision.ram, 'hdd': revision.hdd}
    actual_reserved = {'vcpu': reservation.vcpu, 'ram': reservation.ram, 'hdd': reservation.hdd}
    if any(expected[key] is None or expected[key] != actual_reserved[key] for key in RESOURCES):
        raise WorkflowError('Параметры резерва не совпадают с утверждённой редакцией ВМ. Обратитесь к владельцу стенда.', 409)


def _allocate_vm(item, execution):
    """Transfer reserved capacity into consumed capacity using actual execution values."""
    reservation = Reservation.objects.select_for_update().filter(item=item).first()
    _assert_vm_reservation_matches(item, reservation)
    pool = ResourcePool.objects.select_for_update().get(pk=reservation.pool_id)
    actual = {'vcpu': execution.actual_vcpu, 'ram': execution.actual_ram, 'hdd': execution.actual_hdd}
    reserved = {'vcpu': reservation.vcpu, 'ram': reservation.ram, 'hdd': reservation.hdd}
    for key in RESOURCES:
        total = getattr(pool, f'total_{key}')
        if actual[key] is None:
            raise WorkflowError(f'Не указано фактическое значение {key}.')
        # Capacity already held by this reservation can be reused; only an excess
        # over this reservation consumes additional free capacity.
        free_without_this = None if total is None else (
            total - getattr(pool, f'used_{key}') - getattr(pool, f'reserved_{key}') + reserved[key])
        if actual[key] > 0 and free_without_this is None:
            raise WorkflowError(f'Фактический остаток {key} не подтверждён. Потребление не перенесено.')
        if free_without_this is not None and actual[key] > free_without_this:
            raise WorkflowError(f'Фактический объём {key} превышает доступную ёмкость пула. Потребление не перенесено.')
    for key in RESOURCES:
        setattr(pool, f'reserved_{key}', getattr(pool, f'reserved_{key}') - reserved[key])
        setattr(pool, f'used_{key}', getattr(pool, f'used_{key}') + actual[key])
    pool.save(update_fields=[f'reserved_{key}' for key in RESOURCES] +
              [f'used_{key}' for key in RESOURCES] + ['updated_at'])
    reservation.status = 'Выделено'
    reservation.updated_at = timezone.now()
    reservation.save(update_fields=['status', 'updated_at'])


@transaction.atomic
def transition(demand_id, item_id, actor, data):
    # All writers of a route lock the parent first to serialize aggregate decisions.
    demand = get_object_or_404(Demand.objects.select_for_update(), pk=demand_id)
    item = get_object_or_404(DemandItem.objects.select_for_update(), demand=demand, pk=item_id)
    if not is_assigned(item,demand,actor):
        raise Http404
    previous = item.status
    if (previous != STAGE.get(actor.role) or data.get('stage') != previous
            or not item.current_revision_id or data.get('version') != str(item.current_revision_id)):
        raise WorkflowError('Позиция уже изменилась. Откройте актуальную карточку.',409)

    action = data.get('action')
    comment = data.get('comment','').strip()
    if len(comment)>2000:
        raise WorkflowError('Сократите комментарий до 2000 символов.')
    if action in ('return','reject') and not comment:
        raise WorkflowError('Укажите причину решения.')
    if action == 'agree' and actor.role == Role.OWNER:
        recipient = User.objects.select_for_update().filter(pk=item.approver_id, is_active=True,
                                        role=Role.APPROVER).exclude(pk=demand.initiator_id)
        if not recipient.exists():
            raise WorkflowError('Передача невозможна: нет действующего назначенного утверждающего. '
                                'Проверьте назначение или верните позицию на доработку.')
    if action == 'resubmit' and actor.role == Role.INITIATOR:
        resubmit(item,actor,data)
        target, label = ItemStatus.REVIEW, 'Повторная подача'
    elif action in DECISIONS and actor.role == Role.OWNER:
        target,label = DECISIONS[action]
    elif action in ('return','reject') and actor.role == Role.APPROVER:
        target,label = DECISIONS[action]
    elif action == 'approve' and actor.role == Role.APPROVER:
        revision = item.current_revision
        _ensure_approval_ready(item, revision)
        if item.category == Category.VM:
            _approve_vm(item, revision)
        item.approved_revision = revision
        target, label = ItemStatus.APPROVED, 'Утверждение'
    else:
        raise WorkflowError('Действие недоступно на этом этапе.',403)

    item.status = target
    update_fields = ['status', 'updated_at']
    if action == 'approve':
        update_fields.append('approved_revision')
    elif action == 'resubmit':
        update_fields += ['current_revision', 'pool', 'owner', 'approver', 'executor', 'over_capacity']
    item.save(update_fields=update_fields)
    _record_history(item, actor, label, previous, target, comment)
    demand.status = aggregate_status(demand.items.values_list('status',flat=True))
    demand.save(update_fields=['status','updated_at'])


@transaction.atomic
def transition_execution(demand_id, item_id, actor, data):
    demand = get_object_or_404(Demand.objects.select_for_update(), pk=demand_id)
    item = get_object_or_404(DemandItem.objects.select_for_update(), demand=demand, pk=item_id)
    if actor.role != Role.EXECUTOR or not is_assigned(item, demand, actor):
        raise Http404
    if data.get('version') != str(item.current_revision_id) or data.get('stage') != item.status:
        raise WorkflowError('Позиция уже изменилась. Обновите карточку исполнения.', 409)
    previous = item.status
    action = data.get('action')
    comment = str(data.get('comment', '')).strip()
    if len(comment) > 2000:
        raise WorkflowError('Сократите комментарий до 2000 символов.')

    if action == 'start' and previous == ItemStatus.APPROVED:
        if not item.approved_revision_id or item.approved_revision_id != item.current_revision_id:
            raise WorkflowError('У позиции нет актуальной утверждённой редакции.', 409)
        if item.category == Category.VM:
            reservation = Reservation.objects.select_for_update().filter(item=item).first()
            _assert_vm_reservation_matches(item, reservation)
        if Execution.objects.filter(item=item).exists():
            raise WorkflowError('Исполнение уже было начато.', 409)
        Execution.objects.create(item=item, approved_revision=item.approved_revision,
                                 executor=actor)
        target, label, audit_comment = ItemStatus.EXECUTING, 'Начало исполнения', comment
    elif action == 'complete' and previous == ItemStatus.EXECUTING:
        execution = get_object_or_404(Execution.objects.select_for_update(), item=item, executor=actor)
        _save_actuals(item, execution, item.approved_revision, actor, data)
        if item.category == Category.VM:
            _allocate_vm(item, execution)
        target, label, audit_comment = ItemStatus.DONE, 'Фиксация фактического исполнения', execution.comment
        if execution.deviation_reason:
            audit_comment = f'{audit_comment}\nПричина отклонения: {execution.deviation_reason}'.strip()
    elif action == 'close' and previous == ItemStatus.DONE:
        execution = get_object_or_404(Execution.objects.select_for_update(), item=item, executor=actor)
        if not execution.executed_at:
            raise WorkflowError('Нельзя закрыть позицию без зафиксированного фактического результата.')
        if item.category == Category.VM:
            has_actuals = all(getattr(execution, f'actual_{key}') is not None for key in RESOURCES)
        else:
            has_actuals = execution.actual_quantity is not None
        if not has_actuals:
            raise WorkflowError('Нельзя закрыть позицию без фактических значений.')
        if _execution_deviation(item, execution, item.approved_revision) and not execution.deviation_reason:
            raise WorkflowError('Нельзя закрыть позицию без причины отклонения от плана.')
        execution.closed_at = timezone.now()
        if comment:
            execution.comment = (execution.comment + '\nЗакрытие: ' + comment).strip()
        execution.save(update_fields=['closed_at', 'comment'])
        target, label, audit_comment = ItemStatus.CLOSED, 'Закрытие позиции', comment
    else:
        raise WorkflowError('Действие недоступно на текущем этапе исполнения.', 403)

    item.status = target
    item.save(update_fields=['status', 'updated_at'])
    _record_history(item, actor, label, previous, target, audit_comment)
    demand.status = aggregate_status(demand.items.values_list('status', flat=True))
    demand.save(update_fields=['status', 'updated_at'])
