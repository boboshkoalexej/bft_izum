from django.contrib.auth.decorators import login_required
from django.db import connection, DatabaseError
from django.http import JsonResponse, Http404, HttpResponseForbidden
from django.shortcuts import render
from django.views.decorators.http import require_GET
from .models import Demand, Role
from .services.access import visible_items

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
    return render(request,'dashboard.html',{'demands':demands.order_by('-created_at'),'count':demands.count(),'item_count':items.count()})

@login_required
@require_GET
def request_detail(request,pk):
    items=visible_items(request.user).filter(demand_id=pk).order_by('number')
    demand=Demand.objects.filter(pk=pk).first()
    if not demand or (not items.exists() and not (request.user.role==Role.INITIATOR and demand.initiator_id==request.user.pk)):
        raise Http404
    return render(request,'detail.html',{'demand':demand,'items':items})

@login_required
@require_GET
def request_create(request):
    if request.user.role != Role.INITIATOR:
        return HttpResponseForbidden('Создание заявки доступно только инициатору.')
    return render(request, 'create.html')
