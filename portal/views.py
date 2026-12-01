from django.contrib.auth.decorators import login_required
import hashlib
import json
import uuid
from django.urls import reverse
from django.core.exceptions import RequestDataTooBig
from django.db import connection, DatabaseError, transaction
from django.http import JsonResponse, Http404, HttpResponseForbidden
from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Prefetch
from .analytics import unread_count
from .forms import CorrectionForm
from .services.workflow import (STAGE, EXECUTION_STATES, WorkflowError, initial_fields,
                                is_assigned, transition, transition_execution, revision_changes)
from django.views.decorators.http import require_GET, require_http_methods
from .models import Demand, Role, RequestStatus, User, History, Revision, Execution, ItemStatus
from .services.submission import current_tariff, inventory, validate_item, save_item, assess_shared_pools, profile_for
from .services.access import visible_items
from .services.costing import preview_estimates

@require_GET
def health(request):
    try:
        with connection.cursor() as cursor: cursor.execute('SELECT 1'); cursor.fetchone()
    except DatabaseError:
        return JsonResponse({'status':'unavailable','database':'unavailable'},status=503)
    return JsonResponse({'status':'ok','database':'connected','engine':connection.vendor})

@login_required
@require_GET
def dashboard(request):
    items=visible_items(request.user)
    demands=Demand.objects.filter(initiator=request.user) if request.user.role==Role.INITIATOR else Demand.objects.filter(pk__in=items.values('demand_id'))
    stage = STAGE.get(request.user.role)
    if request.user.role == Role.EXECUTOR:
        inbox = items.filter(status__in=EXECUTION_STATES).order_by('updated_at', 'pk')
    else:
        inbox = items.filter(status=stage).order_by('updated_at', 'pk') if stage else items.none()
    if request.user.role != Role.INITIATOR:
        inbox = inbox.exclude(demand__initiator=request.user)
    return render(request,'dashboard.html',{'unread':unread_count(request.user),'inbox':inbox,'demands':demands.order_by('-created_at'),'count':demands.count(),'item_count':items.count()})

@login_required
@require_GET
def request_detail(request,pk):
    items=visible_items(request.user).filter(demand_id=pk).order_by('number')
    demand=Demand.objects.filter(pk=pk).first()
    if not demand or (not items.exists() and not (request.user.role==Role.INITIATOR and demand.initiator_id==request.user.pk)):
        raise Http404
    items = items.prefetch_related(Prefetch('history_set', queryset=History.objects.select_related(
        'user','revision').order_by('created_at','pk')), Prefetch('revisions',queryset=Revision.objects.order_by('number')))
    execution_by_item = {row.item_id: row for row in Execution.objects.filter(
        item_id__in=[item.pk for item in items]).select_related('executor', 'approved_revision')}
    for item in items:
        item.execution_record = execution_by_item.get(item.pk)
        events = list(item.history_set.all())
        item.latest_decision = events[-1] if events and events[-1].to_status in ('Отклонена','На доработке') else None
        item.can_review = bool(item.current_revision_id and item.status == STAGE.get(request.user.role)
                               and is_assigned(item,demand,request.user))
        item.can_execute = bool(request.user.role == Role.EXECUTOR and item.executor_id == request.user.pk
                                and item.status in EXECUTION_STATES)
    return render(request,'detail.html',{'demand':demand,'items':items})

@login_required
@require_http_methods(["GET", "POST"])
def request_create(request):
    if request.user.role != Role.INITIATOR:
        return HttpResponseForbidden('Создание заявки доступно только инициатору.')
    if request.method == 'GET':
        return render(request, 'create.html', {'inventory': inventory(), 'draft_token': str(uuid.uuid4())})
    if request.content_type != 'application/json':
        return JsonResponse({'message': 'Ожидается JSON.'}, status=415)
    try:
        payload = json.loads(request.body)
    except (ValueError, RecursionError, RequestDataTooBig):
        return JsonResponse({'message': 'Не удалось прочитать заявку.'}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({'message': 'Неверный формат заявки.'}, status=400)
    rows = payload.get('items')
    mode = payload.get('action')
    if mode not in ('preview', 'submit') or not isinstance(rows, list) or not rows:
        return JsonResponse({'message': 'Добавьте хотя бы одну позицию и выберите действие.'}, status=400)
    try:
        token = uuid.UUID(str(payload.get('token')))
    except ValueError:
        return JsonResponse({'message': 'Отсутствует идентификатор отправки. Обновите страницу.'}, status=400)
    key = uuid.uuid5(uuid.NAMESPACE_OID, f'{request.user.pk}/{token}')
    digest = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    with transaction.atomic():
        if mode == 'submit':
            User.objects.select_for_update().get(pk=request.user.pk)
            existing = Demand.objects.filter(submission_key=key, initiator=request.user).first()
            if existing:
                if existing.submission_digest != digest:
                    return JsonResponse({'message': 'Предыдущая версия уже подана. Откройте её в реестре.'}, status=409)
                return registered(existing)
        checked, errors, warnings = [], [], []
        tariff, tariff_issue = current_tariff()
        profile = profile_for(request.user)
        for number, row in enumerate(rows, 1):
            fields, result = (validate_item(row, request.user, tariff, tariff_issue, profile) if isinstance(row, dict)
                              else ({'category': 'Неверный формат позиции.'}, None))
            if fields:
                errors.append({'number': number, 'fields': fields})
            else:
                checked.append(result)
        if errors:
            return JsonResponse({'message': 'Исправьте указанные позиции.', 'errors': errors}, status=422)
        assess_shared_pools(checked)
        if mode == 'preview':
            for number, (_, _, _, values) in enumerate(checked, 1):
                warnings.extend(f'№{number}: {msg}' for msg in values['validation_details']['warnings'])
            return JsonResponse({'message': 'Заявка готова к подаче.', 'warnings': warnings,
                                 **preview_estimates(checked)})
        demand = Demand.objects.create(number=uuid.uuid4().hex.upper(), submission_key=key,
            submission_digest=digest, initiator=request.user, department=request.user.department,
            status=RequestStatus.PROCESSING)
        demand.number = f"ИТ-{demand.pk:07d}"
        demand.save(update_fields=["number"])
        for number, row in enumerate(checked, 1):
            save_item(demand, number, row)
        return registered(demand, status=201)


def registered(demand, status=200):
    return JsonResponse({'number': demand.number, 'url': reverse('request_detail', args=[demand.pk])}, status=status)

@login_required
@require_http_methods(["GET","POST"])
def item_review(request, pk, item_id):
    if request.user.role == Role.EXECUTOR:
        raise Http404
    item = get_object_or_404(visible_items(request.user), demand_id=pk, pk=item_id)
    if not is_assigned(item,item.demand,request.user):
        raise Http404
    error = None
    status = 200
    if request.method == 'POST':
        try:
            transition(pk,item_id,request.user,request.POST)
        except WorkflowError as exc:
            error, status = exc, exc.status
        else:
            return redirect(reverse('request_detail',args=[pk])+f'#position-{item_id}')
    if item.status != STAGE.get(request.user.role) or not item.current_revision_id:
        status = 409
    form = None
    if request.user.role == Role.INITIATOR and status != 409:
        form = CorrectionForm(item.category,request.POST if request.method == 'POST' else None,
                              initial=initial_fields(item))
        if error and error.fields:
            for key, message in error.fields.items():
                form.add_error(key if key in form.fields else None,message)
    current_event = item.history_set.select_related('user').filter(
        revision_id=item.current_revision_id, to_status=item.status).order_by('-pk').first()
    context = {'item':item, 'form':form, 'error':error, 'stale':status==409,
               'current_event':current_event, 'changes':revision_changes(item) if status != 409 else []}
    if current_event and current_event.action == 'Повторная подача':
        context['previous_return'] = item.history_set.select_related('user').filter(
            to_status='На доработке', pk__lt=current_event.pk).order_by('-pk').first()
    return render(request,'item_review.html',context,status=status)


@login_required
@require_http_methods(["GET", "POST"])
def item_execution(request, pk, item_id):
    """Executor-only server-side actions for an assigned approved position."""
    item = get_object_or_404(visible_items(request.user), demand_id=pk, pk=item_id)
    if request.user.role != Role.EXECUTOR or item.executor_id != request.user.pk:
        raise Http404

    error = None
    status = 200
    if request.method == 'POST':
        try:
            transition_execution(pk, item_id, request.user, request.POST)
        except WorkflowError as exc:
            error, status = exc, exc.status
        else:
            return redirect(reverse('request_detail', args=[pk]) + f'#position-{item_id}')

    item.refresh_from_db()
    execution = Execution.objects.filter(item=item).select_related('executor', 'approved_revision').first()
    stale = item.status not in EXECUTION_STATES
    if stale and not error:
        status = 409
    context = {'item': item, 'execution': execution, 'error': error, 'stale': stale,
               'post_data': request.POST if request.method == 'POST' else {}}
    return render(request, 'item_execution.html', context, status=status)
