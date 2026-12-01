from datetime import timedelta
from decimal import Decimal
from django.core.management import call_command
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from .models import Demand, User, Role, History, ItemStatus, NotificationRead
from .analytics import measures


class ExtrasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_demo')
        cls.author=User.objects.get(role=Role.INITIATOR)
        cls.closed=Demand.objects.get(number='DEMO-003').items.get()
        cls.stranger=User.objects.create_user('empty@test.local', department=cls.author.department,
                                              role=Role.INITIATOR,full_name='Другой инициатор')

    def setUp(self):
        self.client.force_login(self.author)

    def test_distinct_and_filters(self):
        full=self.client.get(reverse('statistics')).context
        self.assertEqual(full['demands'],4)
        self.assertGreater(full['total'],4)
        result=self.client.get(reverse('statistics'),{'status':ItemStatus.CLOSED})
        self.assertEqual(result.context['total'],result.context['closed'])
        invalid=self.client.get(reverse('statistics'),{'start':'2027-09-01','end':'2027-01-01'})
        self.assertContains(invalid,'Окончание периода раньше начала')

    def test_private_views(self):
        self.client.force_login(self.stranger)
        for view in ('notifications','deadlines','statistics','plan_fact'):
            res=self.client.get(reverse(view))
            self.assertEqual(res.status_code,200)
            self.assertNotContains(res,'DEMO-003')
        self.assertEqual(self.client.get(reverse('statistics')).context['total'],0)

    def test_receipts_idempotent_and_private(self):
        page=self.client.get(reverse('notifications')).context['page']
        event=page[0]
        self.assertNotEqual(event.user_id,self.author.pk)
        url=reverse('read_notice',args=[event.pk])
        self.assertEqual(self.client.get(url).status_code,405)
        strict=Client(enforce_csrf_checks=True)
        strict.force_login(self.author)
        self.assertEqual(strict.post(url).status_code,403)
        for _ in range(2):self.assertEqual(self.client.post(url).status_code,302)
        self.assertEqual(NotificationRead.objects.filter(event=event,user=self.author).count(),1)
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.post(url).status_code,404)

    def test_closed_and_overdue(self):
        item=Demand.objects.get(number='DEMO-001').items.first()
        when=timezone.now()-timedelta(days=7)
        History.objects.filter(item=item).update(created_at=when)
        type(item).objects.filter(pk=item.pk).update(created_at=when)
        rows=self.client.get(reverse('deadlines'),{'late':'1'}).context['page']
        self.assertIn(item.pk,[obj.pk for _,obj,late in rows if late])
        self.assertNotIn(self.closed.pk,[obj.pk for _,obj,_ in rows])

    def test_plan_fact_zero_absence_and_period(self):
        res=self.client.get(reverse('plan_fact'))
        self.assertContains(res,'DEMO-003')
        self.assertIn(('Стоимость, ₽ · месяц',Decimal('965.31'),Decimal('965.31'),Decimal('0.00'),1),res.context['totals'])
        e=self.closed.execution
        e.actual_cost=Decimal('0')
        self.assertEqual(measures(self.closed)[-1][-1],Decimal('-965.31'))
        e.actual_cost=None
        self.assertIsNone(measures(self.closed)[-1][-1])
        e.executed_at=None
        self.assertIsNone(measures(self.closed)[0][2])
