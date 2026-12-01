from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import connections
from django.test import TransactionTestCase, skipUnlessDBFeature
from django.http import QueryDict
from portal.services.workflow import transition, WorkflowError


from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from portal.models import (Category, Demand, History, ItemStatus, RequestStatus,
                           ResourcePool, Role, RoutingRule, User)


class ReviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_demo')
        cls.users = {u.role:u for u in User.objects.all()}
        cls.pool = ResourcePool.objects.get(name='Учебный пул')

    def setUp(self):
        self.login(Role.INITIATOR)
        self.pc = dict(category='equipment',name='Учебный ноутбук',quantity='3',
                       quarter='2',recipients='Группа А',reason='Новые сотрудники')
        self.vm = dict(category='vm',pool=str(self.pool.pk),vcpu='2',ram='4',hdd='20',
                       start='2027-01-15',reason='Новый проект')
        res = self.client.post(reverse('request_create'),{'token':str(uuid4()),'action':'submit',
                               'items':[self.pc,self.vm]},content_type='application/json')
        self.assertEqual(res.status_code,201)
        self.demand = Demand.objects.get(number=res.json()['number'])
        self.a,self.b = self.demand.items.order_by('number')

    def login(self, role):
        self.client.force_login(self.users[role])

    def url(self, item):
        return reverse('item_review',args=[self.demand.pk,item.pk])

    def act(self,item,action,role,**extra):
        self.login(role)
        item.refresh_from_db()
        return self.client.post(self.url(item),dict({'version':str(item.current_revision_id),
            'stage':item.status,'action':action},**extra))

    def test_mixed_request_two_rounds_and_history(self):
        first = self.a.current_revision_id
        self.assertEqual(self.act(self.b,'agree',Role.OWNER).status_code,302)
        self.assertEqual(self.act(self.a,'return',Role.OWNER,comment='Уточните количество').status_code,302)
        self.assertContains(self.client.get(reverse('dashboard')),'Требуют вашего решения')
        self.login(Role.INITIATOR)
        self.assertContains(self.client.get(self.url(self.a)),'Уточните количество')
        self.assertEqual(self.act(self.a,'resubmit',Role.INITIATOR,**dict(self.pc,quantity='7')).status_code,302)
        self.assertEqual(self.act(self.a,'agree',Role.OWNER).status_code,302)
        self.assertEqual(self.act(self.a,'return',Role.APPROVER,comment='Уточните квартал').status_code,302)
        self.assertEqual(self.act(self.a,'resubmit',Role.INITIATOR,**dict(self.pc,quantity='7',quarter='3')).status_code,302)
        self.a.refresh_from_db()
        self.b.refresh_from_db()
        self.assertEqual((self.a.status,self.a.current_revision.number),(ItemStatus.REVIEW,3))
        self.assertEqual(self.a.revisions.get(pk=first).quantity,3)
        self.assertEqual((self.b.status,self.b.current_revision.number),(ItemStatus.APPROVAL,1))
        self.assertEqual(list(self.a.history_set.order_by('pk').values_list('revision__number',flat=True)),[1,1,2,2,2,3])
        card=self.client.get(reverse('request_detail',args=[self.demand.pk]))
        self.assertContains(card,'Предыдущие редакции')
        self.assertContains(card,'Уточните квартал')

    def test_empty_comment_replay_and_wrong_stage(self):
        for action in ('return','reject'):
            self.assertEqual(self.act(self.a,action,Role.OWNER,comment='   ').status_code,422)
        self.assertEqual(self.act(self.a,'agree',Role.OWNER).status_code,302)
        self.assertEqual(self.act(self.a,'agree',Role.OWNER).status_code,409)
        self.assertEqual(self.act(self.a,'agree',Role.APPROVER).status_code,403)
        self.assertEqual(self.a.history_set.count(),2)

    def test_old_tab_after_correction(self):
        stale = str(self.a.current_revision_id)
        self.act(self.a,'return',Role.OWNER,comment='Уточнить')
        self.act(self.a,'resubmit',Role.INITIATOR,**self.pc)
        self.assertEqual(self.act(self.a,'agree',Role.OWNER,version=stale).status_code,409)

    def test_invalid_correction_preserves_draft_input_and_state(self):
        self.act(self.a,'return',Role.OWNER,comment='Уточнить')
        result=self.act(self.a,'resubmit',Role.INITIATOR,**dict(self.pc,quantity='0',name='Сохранённый ввод'))
        self.assertContains(result,'Сохранённый ввод',status_code=422)
        self.assertEqual(self.a.revisions.count(),1)
        self.assertEqual(self.a.history_set.count(),2)
        self.assertEqual(self.act(self.a,'resubmit',Role.INITIATOR,**self.vm).status_code,422)

    def test_rejection_aggregate_and_independence(self):
        self.act(self.a,'reject',Role.OWNER,comment='Причина 1')
        self.demand.refresh_from_db()
        self.assertEqual(self.demand.status,RequestStatus.PROCESSING)
        self.act(self.b,'agree',Role.OWNER)
        self.act(self.b,'reject',Role.APPROVER,comment='Причина 2')
        self.demand.refresh_from_db()
        self.assertEqual(self.demand.status,RequestStatus.REJECTED)
        self.assertEqual(self.act(self.b,'return',Role.APPROVER,comment='Поздно').status_code,409)

    def test_reassignment_by_pool_and_failed_routing(self):
        self.act(self.b,'return',Role.OWNER,comment='Выберите другой пул')
        self.login(Role.INITIATOR)
        self.assertContains(self.client.get(self.url(self.b)),'2027-01-15')
        pool=ResourcePool.objects.get(name='Стендовый пул')
        rule=RoutingRule.objects.get(category=Category.VM,pool=pool)
        rule.active=False
        rule.save()
        row=dict(self.vm,pool=str(pool.pk))
        self.assertEqual(self.act(self.b,'resubmit',Role.INITIATOR,**row).status_code,422)
        rule.owner=User.objects.create_user('other@example.org',department=self.demand.department,
                                            full_name='Другой владелец',role=Role.OWNER)
        rule.active=True
        rule.save()
        self.assertEqual(self.act(self.b,'resubmit',Role.INITIATOR,**row).status_code,302)
        self.b.refresh_from_db()
        self.assertEqual(self.b.owner_id,rule.owner_id)
        self.assertEqual(self.b.revisions.get(number=1).validation_details['pool_name'],'Учебный пул')
        self.assertEqual(self.act(self.b,'agree',Role.OWNER).status_code,404)
        self.client.force_login(rule.owner)
        self.assertContains(self.client.get(self.url(self.b)),'Согласовать')

    def test_denied_actions_and_csrf(self):
        self.assertEqual(self.act(self.a,'agree',Role.EXECUTOR).status_code,404)
        self.assertEqual(self.act(self.a,'agree',Role.INITIATOR).status_code,409)
        client=Client(enforce_csrf_checks=True)
        client.force_login(self.users[Role.OWNER])
        self.assertEqual(client.post(self.url(self.a),{'action':'agree'}).status_code,403)
        other=User.objects.create_user('other@example.org',department=self.demand.department,
                                       full_name='Посторонний',role=Role.INITIATOR)
        self.client.force_login(other)
        self.assertEqual(self.client.get(self.url(self.a)).status_code,404)
        self.demand.initiator=self.users[Role.OWNER]
        self.demand.save()
        self.assertEqual(self.act(self.a,'agree',Role.OWNER).status_code,404)

    def test_rollback_if_audit_write_fails(self):
        with patch.object(History.objects,'create',side_effect=RuntimeError('failure')), self.assertRaises(RuntimeError):
            self.act(self.a,'agree',Role.OWNER)
        self.a.refresh_from_db()
        self.assertEqual(self.a.status,ItemStatus.REVIEW)
        self.assertEqual(self.a.history_set.count(),1)

    def test_handoff_keeps_review_when_approver_is_inactive(self):
        approver=self.users[Role.APPROVER]
        approver.is_active=False
        approver.save()
        reply=self.act(self.a,'agree',Role.OWNER)
        self.assertContains(reply,'нет действующего назначенного утверждающего',status_code=422)
        self.a.refresh_from_db()
        self.assertEqual(self.a.status,ItemStatus.REVIEW)
        self.assertEqual(self.a.history_set.count(),1)
        self.assertEqual(self.act(self.a,'return',Role.OWNER,comment='Проверить назначение').status_code,302)

    def test_reviewer_can_see_what_changed_and_why(self):
        self.act(self.a,'return',Role.OWNER,comment='Добавить лицензии')
        self.act(self.a,'resubmit',Role.INITIATOR,comment='Исправлено по списку',
                 **dict(self.pc,quantity='7'))
        self.login(Role.OWNER)
        review=self.client.get(self.url(self.a))
        self.assertContains(review,'Добавить лицензии')
        self.assertContains(review,'Исправлено по списку')
        self.assertEqual(review.context['changes'],[('Количество',3,7)])
        self.act(self.a,'agree',Role.OWNER,comment='Количество подтверждено')
        self.login(Role.APPROVER)
        self.assertContains(self.client.get(self.url(self.a)),'Количество подтверждено')


class ConcurrentReviewTests(TransactionTestCase):
    @skipUnlessDBFeature('has_select_for_update')
    def test_simultaneous_opposite_decisions(self):
        call_command('seed_demo')
        demand=Demand.objects.get(number='DEMO-001')
        item=demand.items.get(number=1)
        version=str(item.current_revision_id)
        gate=Barrier(2,timeout=10)

        def decide(action):
            try:
                owner=User.objects.get(role=Role.OWNER)
                data=QueryDict(mutable=True)
                data.update({'stage':ItemStatus.REVIEW,'version':version,
                             'action':action,'comment':'Решение владельца'})
                gate.wait()
                try:
                    transition(demand.pk,item.pk,owner,data)
                except WorkflowError as error:
                    return error.status
                return 200
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as threads:
            results=list(threads.map(decide,['agree','reject']))
        self.assertEqual(sorted(results),[200,409])
        self.assertEqual(item.history_set.count(),1)
        item.refresh_from_db()
        self.assertEqual(item.history_set.get().to_status,item.status)
