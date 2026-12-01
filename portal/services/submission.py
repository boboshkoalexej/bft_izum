"""Validate the complete first submission before creating any workflow records."""
from collections import defaultdict
import re
from datetime import date
from decimal import Decimal
from django.utils import timezone
from django.db.models import Q
from portal.models import (CatalogItem, Category, DemandItem, History, ItemStatus,
                           ConsumptionProfile, ResourcePool, Revision, Role, RoutingRule, Tariff)
from .domain import monthly_cost
from .costing import catalog_estimate, mark_shared_warning, has_deficit

CATEGORIES = {'equipment': Category.EQUIPMENT, 'software': Category.SOFTWARE, 'vm': Category.VM}
RESOURCES = ('vcpu', 'ram', 'hdd')
OPERATIONS = {'purchase': 'Закупка', 'renewal': 'Продление'}


def current_tariff():
    today = timezone.localdate()
    candidates = list(Tariff.objects.filter(active=True, valid_from__lte=today)
                      .filter(Q(valid_to=None) | Q(valid_to__gte=today))[:2])
    if len(candidates) > 1:
        sources = '; '.join(f'{t.version}: {t.vcpu_rate}/{t.ram_rate}/{t.hdd_rate} ₽ '
                            f'(период: {t.period or "не указан"})' for t in candidates)
        return None, 'Нет однозначной действующей месячной ставки. Пересекаются версии: '+sources+'.'
    if len(candidates) == 1:
        tariff = candidates[0]
        if tariff.period == 'месяц' and all(getattr(tariff, r+'_rate') >= 0 for r in RESOURCES):
            return tariff, ''
        return None, f'Тариф {tariff.version}: проверьте период и ставки. Месячная оценка недоступна.'
    return None, 'Действующий тариф отсутствует. Оценка недоступна.'


def profile_for(user):
    return ConsumptionProfile.objects.filter(department_id=user.department_id).first()


def inventory():
    pools = list(ResourcePool.objects.order_by('pk'))
    tariff, issue = current_tariff()
    return {'pools': [{'id': str(p.pk), 'name': p.name, 'free': [
        None if getattr(p, 'total_'+r) is None else
        getattr(p, 'total_'+r)-getattr(p, 'used_'+r)-getattr(p, 'reserved_'+r)
        for r in RESOURCES]} for p in pools],
        'tariff_issue': issue, 'tariff': None if tariff is None else {'version': tariff.version, 'test': tariff.test,
            'rates': [str(getattr(tariff, r+'_rate')) for r in RESOURCES]}}


def validate_item(data, user, tariff, tariff_issue, profile):
    errors, notes, values = {}, [], {}
    category = CATEGORIES.get(data.get('category')) if isinstance(data.get('category'), str) else None
    pool = None
    deficit = {}
    def string(key, label, limit):
        value = data.get(key, '')
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
            errors[key] = f'{label}: заполните поле (до {limit} символов).'
            return ''
        return value.strip()

    def integer(key, label, minimum, maximum=2147483647):
        raw = data.get(key)
        digits = str(raw) if type(raw) in (str, int) else ''
        significant = digits.lstrip('0') or '0'
        if re.fullmatch(r'[0-9]+', digits) and len(significant) <= 10:
            value = int(significant)
            if minimum <= value <= maximum:
                return value
        errors[key] = f'{label}: укажите целое число от {minimum} до {maximum}.'
        return None

    values['justification'] = string('reason', 'Обоснование', 2000)
    if not category:
        errors['category'] = 'Выберите категорию позиции.'
        return errors, None
    if category == Category.VM:
        if data.get('tariff', 'auto') == 'unknown':
            tariff = None
            tariff_issue = tariff_issue or 'Для позиции указано, что тариф требует сверки.'
        elif data.get('tariff', 'auto') != 'auto':
            errors['tariff'] = 'Выберите доступный вариант тарифа.'
        pool_id = integer('pool', 'Пул', 1)
        pool = ResourcePool.objects.filter(pk=pool_id).first()
        if not pool:
            errors['pool'] = 'Выберите существующий пул ресурсов.'
        amounts = [integer(r, label, 0) for r, label in zip(RESOURCES, ('vCPU','RAM','HDD'))]
        values.update(zip(RESOURCES, amounts))
        values['volume_type'] = 'Дополнительный'
        if amounts == [0, 0, 0]:
            errors['vcpu'] = 'Запросите хотя бы один ресурс больше нуля.'
        for key in ('start','end'):
            raw = data.get(key, '')
            if raw != '':
                try:
                    if not isinstance(raw,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',raw):
                        raise ValueError
                    value = date.fromisoformat(raw)
                    if value.year < 1000:
                        raise ValueError
                    values[key+'_date'] = value
                except ValueError:
                    errors[key] = 'Укажите существующую дату в формате ГГГГ-ММ-ДД.'
        if 'end_date' in values and 'start_date' in values and values['end_date'] < values['start_date']:
            errors['end'] = 'Окончание проекта раньше начала.'
        if profile and amounts[0] != amounts[2] and amounts == [profile.hdd, profile.ram, profile.vcpu]:
            notes.append(f'Проверьте vCPU и HDD: после перестановки объёмы совпадают с текущим '
                         f'профилем подразделения ({profile.vcpu:g} vCPU, {profile.ram:g} ГБ RAM, '
                         f'{profile.hdd:g} ГБ HDD). Источник: {profile.source}. Введённые значения сохранены.')
        if pool and None not in amounts:
            for resource, quantity in zip(RESOURCES, amounts):
                capacity = getattr(pool, 'total_'+resource)
                if capacity is None and quantity:
                    deficit[resource] = None
                    notes.append(f'Остаток не проверен: нет данных о ёмкости {resource}.')
                    continue
                free = (capacity or 0) - getattr(pool, 'used_'+resource) - getattr(pool, 'reserved_'+resource)
                deficit[resource] = max(0, quantity-free) if quantity else 0
                if deficit[resource]:
                    notes.append(f'Дефицит {resource}: {deficit[resource]}.')
        if tariff and None not in amounts:
            cost = monthly_cost(amounts, [getattr(tariff,r+'_rate') for r in RESOURCES])
            if cost <= Decimal('999999999999.99'):
                values.update(tariff=tariff, estimated_cost=cost, test_estimate=tariff.test, cost_period=tariff.period)
            else:
                notes.append('Оценка превышает диапазон хранения стоимости.')
        elif not tariff:
            notes.append(tariff_issue)
    else:
        values.update(requested_name=string('name','Наименование',255),
                      quantity=integer('quantity','Количество',1),
                      recipients=string('recipients','Получатели',255),
                      quarter=integer('quarter','Квартал',1,4))
        if category == Category.SOFTWARE:
            op = data.get('operation')
            if not isinstance(op,str) or op not in OPERATIONS:
                errors['operation'] = 'Выберите закупку или продление.'
            else:
                values['operation'] = OPERATIONS[op]
        matches = list(CatalogItem.objects.filter(category=category, active=True,
                       name__iexact=values['requested_name'])[:2])
        if len(matches) == 1:
            values['catalog_item'] = matches[0]
            if matches[0].in_registry is False:
                notes.append('Каталог запрещает утверждение позиции.')
            elif matches[0].in_registry is None:
                notes.append('Принадлежность к реестру не подтверждена.')
            estimate, cost_warning = catalog_estimate(matches[0], values['quantity'])
            values.update(estimate)
            if cost_warning:
                notes.append(cost_warning)
        else:
            notes.append('Нет однозначного соответствия каталогу. Требуется сверка до утверждения.')

    routes = list(RoutingRule.objects.filter(category=category, pool=pool, active=True,
                  owner__role=Role.OWNER, owner__is_active=True,
                  approver__role=Role.APPROVER, approver__is_active=True,
                  executor__role=Role.EXECUTOR, executor__is_active=True)[:2])
    if len(routes) != 1:
        errors['route'] = 'Нет однозначного маршрута. Проверьте категорию и пул или обратитесь к администратору.'
    if errors:
        return errors, None
    unknown_requested_capacity = any(deficit.get(resource) is None and (values.get(resource) or 0) > 0
                                     for resource in RESOURCES)
    validation_status = ('Не проверено' if unknown_requested_capacity else
                         'Предупреждение' if notes else 'Корректно')
    values.update(validation_status=validation_status,
                  validation_details={'warnings': notes}, deficit_details=deficit, author=user)
    if pool:
        values['validation_details'].update(pool_name=pool.name, tariff_choice=data.get('tariff','auto'))
    return {}, (category, pool, routes[0], values)


def assess_shared_pools(checked):
    groups = defaultdict(list)
    for _, pool, _, values in checked:
        if pool:
            groups[pool].append(values)
    for pool, revisions in groups.items():
        for resource in RESOURCES:
            contributors = [r for r in revisions if r[resource] > 0]
            capacity = getattr(pool, 'total_'+resource)
            if len(contributors) < 2 or capacity is None:
                continue
            requested = sum(r[resource] for r in contributors)
            free = capacity-getattr(pool,'used_'+resource)-getattr(pool,'reserved_'+resource)
            if requested > free:
                for revision in contributors:
                    details = revision['validation_details']
                    details.setdefault('shared_deficit', {})[resource] = requested-free
                    details['warnings'].append(f'{pool.name}: суммарный дефицит {resource} — {requested-free}. '
                                               f'Позиции вместе запрашивают {requested}, доступно {free}.')
                    mark_shared_warning(revision)


def save_item(demand, number, checked):
    category, pool, route, values = checked
    item = DemandItem.objects.create(demand=demand, number=number, category=category, pool=pool,
        status=ItemStatus.REVIEW, owner_id=route.owner_id, approver_id=route.approver_id,
        executor_id=route.executor_id, over_capacity=has_deficit(values))
    revision = Revision.objects.create(item=item, number=1, **values)
    item.current_revision = revision
    item.save(update_fields=['current_revision'])
    History.objects.create(item=item, revision=revision, user=demand.initiator, role=Role.INITIATOR,
                           action='Подача заявки', from_status=ItemStatus.DRAFT, to_status=ItemStatus.REVIEW)
