from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Exists, OuterRef, Subquery
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .models import Category, History, ItemStatus, NotificationRead
from .services.access import visible_items
from .services.costing import PERIODS


class Filters(forms.Form):
    category = forms.ChoiceField(label='Категория', required=False, choices=[('', 'Все категории'), *Category.choices])
    status = forms.ChoiceField(label='Статус позиции', required=False, choices=[('', 'Все статусы'), *ItemStatus.choices])
    start = forms.DateField(label='Регистрация с', required=False, widget=forms.DateInput(attrs={'type':'date'}))
    end = forms.DateField(label='По', required=False, widget=forms.DateInput(attrs={'type':'date'}))

    def clean(self):
        data = super().clean()
        if data.get('start') and data.get('end') and data['start'] > data['end']:
            raise forms.ValidationError('Окончание периода раньше начала.')
        return data


def selection(request):
    form = Filters(request.GET)
    items = visible_items(request.user)
    if not form.is_valid():
        return form,items.none()
    for field in ('status','category'):
        if form.cleaned_data[field]:
            items = items.filter(**{field:form.cleaned_data[field]})
    for field,lookup,bound in [('start','gte',time.min),('end','lte',time.max)]:
        if form.cleaned_data[field]:
            when = timezone.make_aware(datetime.combine(form.cleaned_data[field],bound))
            items = items.filter(**{'demand__created_at__'+lookup:when})
    return form,items


def feed(user):
    accessible = visible_items(user).values('pk')
    receipts = NotificationRead.objects.filter(user=user,event_id=OuterRef('pk'))
    return History.objects.filter(item_id__in=accessible).exclude(user=user).annotate(seen=Exists(receipts))


def unread_count(user):
    return feed(user).filter(seen=False).count()


def page_context(request, query):
    params = request.GET.copy()
    params.pop('page',None)
    return {'page':Paginator(query,20).get_page(request.GET.get('page')), 'params':params.urlencode()}


@login_required
@require_GET
def notifications(request):
    events = feed(request.user).select_related('item__demand','revision','user').order_by('-pk')
    return render(request,'notices.html',page_context(request,events))


@login_required
@require_POST
def read_notice(request,pk):
    event = get_object_or_404(feed(request.user), pk=pk)
    NotificationRead.objects.get_or_create(user=request.user,event=event)
    return redirect('notifications')


@login_required
@require_GET
def statistics(request):
    form,items = selection(request)
    total = items.count()
    def distribution(field):
        rows = list(items.values(field).annotate(n=Count('pk')).order_by('-n',field))
        return [(row[field],row['n'],round(100*row['n']/total)) for row in rows]
    return render(request,'statistics.html',{'form':form,'total':total,
        'demands':items.values('demand_id').distinct().count(),
        'closed':items.filter(status=ItemStatus.CLOSED).count(),
        'groups':[('По статусам',distribution('status')),('По категориям',distribution('category'))]})


@login_required
@require_GET
def deadlines(request):
    form,items = selection(request)
    rules = settings.STAGE_HOURS
    stages = History.objects.filter(item_id=OuterRef('pk'),to_status=OuterRef('status')).order_by('-created_at','-pk')
    now = timezone.now()
    rows = []
    for item in items.filter(status__in=rules).annotate(entered=Subquery(stages.values('created_at')[:1])):
        due = (item.entered or item.created_at) + timedelta(hours=rules[item.status])
        rows.append((due,item,due<=now))
    rows.sort(key=lambda r:(r[0],r[1].pk))
    overdue = sum(row[2] for row in rows)
    if request.GET.get('late')=='1':
        rows = [r for r in rows if r[2]]
    return render(request,'deadlines.html',dict(page_context(request,rows),form=form,overdue=overdue))


def measures(item):
    plan=item.approved_revision
    execution=getattr(item,'execution',None)
    recorded=execution and execution.executed_at and execution.approved_revision_id==plan.pk
    fields = [('vCPU','vcpu'),('RAM, ГБ','ram'),('HDD, ГБ','hdd')] if item.category==Category.VM else [
        ('Лицензии, шт.' if item.category==Category.SOFTWARE else 'Оборудование, шт.','quantity')]
    fields.append(('Стоимость, ₽ · '+(plan.cost_period or 'период не указан'),'cost'))
    result=[]
    for label,field in fields:
        expected=plan.estimated_cost if field=='cost' else getattr(plan,field)
        actual=getattr(execution,'actual_'+field) if recorded else None
        comparable = field!='cost' or plan.cost_period in PERIODS
        delta = actual-expected if actual is not None and expected is not None and comparable else None
        result.append((label,expected,actual,delta))
    return result


@login_required
@require_GET
def plan_fact(request):
    form,items=selection(request)
    items=items.filter(approved_revision__isnull=False).select_related('execution').order_by('-demand_id','number')
    sums=defaultdict(lambda:[Decimal(0),Decimal(0),0])
    for item in items.iterator(chunk_size=250):
        for label,plan,actual,delta in measures(item):
            if delta is not None:
                sums[label][0]+=plan
                sums[label][1]+=actual
                sums[label][2]+=1
    context=page_context(request,items)
    for item in context['page']:
        item.rows=measures(item)
    context.update(form=form,totals=[(k,p,a,a-p,n) for k,(p,a,n) in sums.items()])
    return render(request,'plan_fact.html',context)
