from datetime import date
from decimal import Decimal
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from portal.models import (
    CatalogItem,
    Category,
    ConsumptionProfile,
    Demand,
    DemandItem,
    Department,
    Execution,
    History,
    ItemStatus,
    RequestStatus,
    Reservation,
    ResourcePool,
    Revision,
    Role,
    Tariff,
    User,
)
from portal.services.access import visible_items
from portal.services.domain import aggregate_status, monthly_cost, shortage


class SkeletonTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        dep = Department.objects.create(code='T', name='Test')
        cls.a = User.objects.create_user('a@test.local', 'test-password', department=dep, full_name='A', role=Role.INITIATOR)
        cls.b = User.objects.create_user('b@test.local', 'test-password', department=dep, full_name='B', role=Role.INITIATOR)
        cls.owner = User.objects.create_user('owner@test.local', 'test-password', department=dep, full_name='Owner', role=Role.OWNER)
        cls.demand = Demand.objects.create(number='TEST-1', initiator=cls.a, department=dep)
        DemandItem.objects.create(demand=cls.demand, number=1, category=Category.VM, owner=cls.owner)
        DemandItem.objects.create(demand=cls.demand, number=2, category=Category.SOFTWARE)

    def test_health(self):
        self.assertEqual(self.client.get(reverse('health')).status_code, 200)

    def test_login(self):
        self.assertTrue(self.client.login(email='a@test.local', password='test-password'))
        self.assertContains(self.client.get(reverse('dashboard')), 'TEST-1')

    def test_anonymous_redirect(self):
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 302)

    def test_other_initiator_denied(self):
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse('request_detail', args=[self.demand.pk])).status_code, 404)

    def test_owner_only_assigned_items(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse('request_detail', args=[self.demand.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['items'].values_list('number', flat=True)), [1])

    def test_create_prototype_initiator(self):
        self.client.force_login(self.a)
        self.assertContains(self.client.get(reverse('request_create')), 'Создание заявки')

    def test_create_prototype_other_role(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse('request_create')).status_code, 403)

    def test_create_rejects_unsupported_content_type(self):
        self.client.force_login(self.a)
        self.assertEqual(self.client.post(reverse('request_create')).status_code, 415)


class DomainAndIntegrityTests(TestCase):
    def test_vm_cost_reference_examples(self):
        rates = ('15.3420', '119.1310', '22.9050')
        self.assertEqual(monthly_cost((2, 4, 20), rates), Decimal('965.31'))
        self.assertEqual(monthly_cost((6, 4, 20), rates), Decimal('1026.68'))
        with self.assertRaises(ValueError):
            monthly_cost((-1, 4, 20), rates)

    def test_vm_shortage_and_unknown_pool(self):
        self.assertEqual(shortage((2, 4, 20), (100, 256, 2000), (95, 224, 1800), (0, 0, 0)), (0, 0, 0))
        self.assertEqual(shortage((6, 4, 20), (100, 256, 2000), (95, 224, 1800), (0, 0, 0)), (1, 0, 0))
        self.assertIsNone(shortage((2, 4, 20), (None, None, None), (0, 0, 0), (0, 0, 0)))

    def test_demand_status_aggregation(self):
        self.assertEqual(aggregate_status([ItemStatus.DRAFT]), RequestStatus.DRAFT)
        self.assertEqual(aggregate_status([ItemStatus.CLOSED, ItemStatus.REVIEW]), RequestStatus.PROCESSING)
        self.assertEqual(aggregate_status([ItemStatus.CLOSED, ItemStatus.REJECTED]), RequestStatus.COMPLETE)
        self.assertEqual(aggregate_status([ItemStatus.REJECTED, ItemStatus.REJECTED]), RequestStatus.REJECTED)

    def test_double_reservation_blocked_by_db(self):
        dep = Department.objects.create(code='DB1', name='Отдел БД')
        user = User.objects.create_user('u@db.local', 'pass1234', department=dep, full_name='U', role=Role.INITIATOR)
        pool = ResourcePool.objects.create(name='Пул тест', total_vcpu=10, total_ram=32, total_hdd=100)
        demand = Demand.objects.create(number='DB-001', initiator=user, department=dep)
        item = DemandItem.objects.create(demand=demand, number=1, category=Category.VM, pool=pool)
        rev = Revision.objects.create(item=item, number=1, justification='Тест', vcpu=2, ram=4, hdd=20, author=user)

        Reservation.objects.create(item=item, pool=pool, revision=rev, vcpu=2, ram=4, hdd=20, status='Зарезервировано')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Reservation.objects.create(item=item, pool=pool, revision=rev, vcpu=2, ram=4, hdd=20, status='Зарезервировано')

    def test_revision_constraints(self):
        dep = Department.objects.create(code='DB2', name='Отдел БД 2')
        user = User.objects.create_user('u2@db.local', 'pass1234', department=dep, full_name='U2', role=Role.INITIATOR)
        demand = Demand.objects.create(number='DB-002', initiator=user, department=dep)
        item = DemandItem.objects.create(demand=demand, number=1, category=Category.EQUIPMENT)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Revision.objects.create(item=item, number=1, justification='Неверный квартал', quantity=1, quarter=5, author=user)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Revision.objects.create(
                    item=item, number=2, justification='Неверные даты',
                    start_date=date(2027, 5, 10), end_date=date(2027, 5, 1), author=user,
                )


class SeedDemoAndAccessTests(TestCase):
    def test_seed_demo_creates_complete_dataset_idempotently(self):
        call_command('seed_demo')
        call_command('seed_demo')

        self.assertEqual(User.objects.filter(email__endswith='@demo.local').count(), 4)
        self.assertEqual(ResourcePool.objects.count(), 4)
        self.assertTrue(Tariff.objects.filter(version='DEMO-MONTH', active=True).exists())
        self.assertEqual(CatalogItem.objects.count(), 4)
        self.assertTrue(ConsumptionProfile.objects.filter(department__code='DEMO').exists())
        self.assertEqual(
            Demand.objects.filter(number__in=['DEMO-001', 'DEMO-002', 'DEMO-003', 'DEMO-EXEC-001']).count(),
            4,
        )

        # Проверка DEMO-002: дефицит ВМ и 2 редакции после возврата на доработку
        d2_vm = DemandItem.objects.get(demand__number='DEMO-002', number=1)
        self.assertTrue(d2_vm.over_capacity)
        self.assertEqual(d2_vm.current_revision.estimated_cost, Decimal('1026.68'))

        d2_sw = DemandItem.objects.get(demand__number='DEMO-002', number=2)
        self.assertEqual(d2_sw.revisions.count(), 2)
        self.assertEqual(History.objects.filter(item=d2_sw).count(), 4)

        # Проверка DEMO-003: завершённый цикл с резервом и исполнением
        d3_item = DemandItem.objects.get(demand__number='DEMO-003', number=1)
        self.assertEqual(d3_item.status, ItemStatus.CLOSED)
        self.assertTrue(Reservation.objects.filter(item=d3_item, status='Выделено').exists())
        self.assertTrue(Execution.objects.filter(item=d3_item).exists())

        # Проверка видимости позиций по ролям (3 + 2 + 2 + 1 = 8)
        initiator = User.objects.get(email='initiator@demo.local')
        approver = User.objects.get(email='approver@demo.local')
        self.assertEqual(visible_items(initiator).count(), 8)
        self.assertEqual(visible_items(approver).count(), 8)
