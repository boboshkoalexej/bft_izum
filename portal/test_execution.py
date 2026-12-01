from uuid import uuid4

from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from portal.models import (Demand, Execution, ItemStatus, Reservation, ResourcePool,
                           Role, User)


class ExecutionWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_demo')
        cls.users = {user.role: user for user in User.objects.all()}
        cls.pool = ResourcePool.objects.get(name='Учебный пул')

    def login(self, role):
        self.client.force_login(self.users[role])

    def submit(self, row):
        self.login(Role.INITIATOR)
        response = self.client.post(reverse('request_create'), {
            'token': str(uuid4()), 'action': 'submit', 'items': [row],
        }, content_type='application/json')
        self.assertEqual(response.status_code, 201, response.content)
        demand = Demand.objects.get(number=response.json()['number'])
        return demand, demand.items.get(number=1)

    def review_action(self, demand, item, role, action, **extra):
        self.login(role)
        item.refresh_from_db()
        return self.client.post(reverse('item_review', args=[demand.pk, item.pk]), {
            'version': str(item.current_revision_id), 'stage': item.status,
            'action': action, **extra,
        })

    def approve(self, demand, item):
        response = self.review_action(demand, item, Role.OWNER, 'agree')
        self.assertEqual(response.status_code, 302, response.content)
        response = self.review_action(demand, item, Role.APPROVER, 'approve')
        self.assertEqual(response.status_code, 302, response.content)
        item.refresh_from_db()
        self.assertEqual(item.status, ItemStatus.APPROVED)

    def execute_action(self, demand, item, action, **extra):
        self.login(Role.EXECUTOR)
        item.refresh_from_db()
        payload = {'version': str(item.current_revision_id), 'stage': item.status,
                   'action': action, **extra}
        return self.client.post(reverse('item_execution', args=[demand.pk, item.pk]), payload)

    def equipment_row(self):
        return {'category': 'equipment', 'name': 'Учебный ноутбук', 'quantity': '3',
                'quarter': '2', 'recipients': 'Группа А', 'reason': 'Новые сотрудники'}

    def vm_row(self, pool=None, vcpu='2'):
        return {'category': 'vm', 'pool': str(pool.pk if pool else self.pool.pk), 'vcpu': vcpu,
                'ram': '4', 'hdd': '20', 'start': '2027-01-15', 'reason': 'Новый проект'}

    def test_equipment_full_lifecycle_and_deviation_reason(self):
        demand, item = self.submit(self.equipment_row())
        self.approve(demand, item)

        self.assertEqual(self.execute_action(demand, item, 'start').status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.status, ItemStatus.EXECUTING)
        self.assertTrue(Execution.objects.filter(item=item, executor=self.users[Role.EXECUTOR]).exists())

        response = self.execute_action(demand, item, 'complete', actual_quantity='2',
                                       actual_cost='900.00', comment='Передано два ноутбука')
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, 'Укажите причину отклонения', status_code=422)

        response = self.execute_action(demand, item, 'complete', actual_quantity='2',
                                       actual_cost='900.00', comment='Передано два ноутбука',
                                       deviation_reason='Третья единица ожидает поставку')
        self.assertEqual(response.status_code, 302, response.content)
        item.refresh_from_db()
        execution = Execution.objects.get(item=item)
        self.assertEqual(item.status, ItemStatus.DONE)
        self.assertIsNotNone(execution.executed_at)
        self.assertEqual(execution.actual_quantity, 2)
        self.assertTrue(execution.deviation_reason)

        response = self.execute_action(demand, item, 'close')
        self.assertEqual(response.status_code, 302, response.content)
        item.refresh_from_db()
        self.assertEqual(item.status, ItemStatus.CLOSED)
        self.assertIsNotNone(Execution.objects.get(item=item).closed_at)
        demand.refresh_from_db()
        self.assertEqual(demand.status, 'Завершена')
        self.assertEqual(list(item.history_set.values_list('to_status', flat=True)), [
            ItemStatus.REVIEW, ItemStatus.APPROVAL, ItemStatus.APPROVED,
            ItemStatus.EXECUTING, ItemStatus.DONE, ItemStatus.CLOSED,
        ])

    def test_vm_reservation_transfers_to_consumption_using_actuals(self):
        demand, item = self.submit(self.vm_row())
        self.approve(demand, item)

        pool = ResourcePool.objects.get(pk=self.pool.pk)
        pool.refresh_from_db()
        self.assertEqual((pool.reserved_vcpu, pool.reserved_ram, pool.reserved_hdd), (2, 4, 20))
        reservation = Reservation.objects.get(item=item)
        self.assertEqual(reservation.status, 'Зарезервировано')

        self.assertEqual(self.execute_action(demand, item, 'start').status_code, 302)
        response = self.execute_action(demand, item, 'complete', actual_vcpu='2', actual_ram='4',
                                       actual_hdd='18', comment='Виртуальная машина создана',
                                       deviation_reason='Выделено на 2 ГБ HDD меньше согласованного')
        self.assertEqual(response.status_code, 302, response.content)

        pool.refresh_from_db()
        reservation.refresh_from_db()
        self.assertEqual((pool.reserved_vcpu, pool.reserved_ram, pool.reserved_hdd), (0, 0, 0))
        self.assertEqual((pool.used_vcpu, pool.used_ram, pool.used_hdd), (2, 4, 18))
        self.assertEqual(reservation.status, 'Выделено')
        self.assertEqual(self.execute_action(demand, item, 'close').status_code, 302)

    def test_unknown_or_insufficient_vm_capacity_blocks_approval(self):
        unknown_pool = ResourcePool.objects.get(name='Пул без данных об остатке')
        for selected_pool, cpu in ((unknown_pool, '2'), (self.pool, '6')):
            demand, item = self.submit(self.vm_row(pool=selected_pool, vcpu=cpu))
            self.assertEqual(self.review_action(demand, item, Role.OWNER, 'agree').status_code, 302)
            response = self.review_action(demand, item, Role.APPROVER, 'approve')
            self.assertEqual(response.status_code, 422)
            item.refresh_from_db()
            self.assertEqual(item.status, ItemStatus.APPROVAL)
            self.assertFalse(Reservation.objects.filter(item=item).exists())

    def test_execution_urls_and_actions_are_scoped_to_assigned_executor(self):
        demand, item = self.submit(self.equipment_row())
        self.approve(demand, item)
        url = reverse('item_execution', args=[demand.pk, item.pk])
        for role in (Role.INITIATOR, Role.OWNER, Role.APPROVER):
            self.login(role)
            self.assertEqual(self.client.get(url).status_code, 404)

        other_executor = User.objects.create_user(
            'other-executor@example.org', password='test-pass', department=item.demand.department,
            full_name='Другой исполнитель', role=Role.EXECUTOR,
        )
        self.client.force_login(other_executor)
        self.assertEqual(self.client.get(url).status_code, 404)

        self.login(Role.EXECUTOR)
        review_url = reverse('item_review', args=[demand.pk, item.pk])
        self.assertEqual(self.client.get(review_url).status_code, 404)
        self.assertEqual(self.client.post(review_url, {'action': 'approve'}).status_code, 404)

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.users[Role.EXECUTOR])
        csrf_response = csrf_client.post(url, {
            'version': str(item.current_revision_id), 'stage': item.status, 'action': 'start'
        })
        self.assertEqual(csrf_response.status_code, 403)

    def test_known_actual_cost_deviation_requires_reason(self):
        demand, item = self.submit(self.vm_row())
        self.approve(demand, item)
        self.assertEqual(self.execute_action(demand, item, 'start').status_code, 302)

        response = self.execute_action(demand, item, 'complete', actual_vcpu='2', actual_ram='4',
                                       actual_hdd='20', actual_cost='999.99',
                                       comment='ВМ создана, получена стоимость')
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, 'Укажите причину отклонения', status_code=422)

        response = self.execute_action(demand, item, 'complete', actual_vcpu='2', actual_ram='4',
                                       actual_hdd='20', actual_cost='999.99',
                                       comment='ВМ создана, получена стоимость',
                                       deviation_reason='Фактическая ставка отличается от тестовой')
        self.assertEqual(response.status_code, 302, response.content)

    def test_vm_start_requires_reservation_for_exact_approved_revision(self):
        demand, item = self.submit(self.vm_row())
        self.approve(demand, item)
        reservation = Reservation.objects.get(item=item)
        reservation.vcpu = 1
        reservation.save(update_fields=['vcpu'])

        response = self.execute_action(demand, item, 'start')
        self.assertEqual(response.status_code, 409)
        item.refresh_from_db()
        self.assertEqual(item.status, ItemStatus.APPROVED)
        self.assertFalse(Execution.objects.filter(item=item).exists())

    def test_actual_vm_cannot_exceed_approved_plan(self):
        demand, item = self.submit(self.vm_row())
        self.approve(demand, item)
        self.assertEqual(self.execute_action(demand, item, 'start').status_code, 302)
        response = self.execute_action(demand, item, 'complete', actual_vcpu='3', actual_ram='4',
                                       actual_hdd='20', comment='Попытка выделить лишний vCPU')
        self.assertEqual(response.status_code, 422)
        item.refresh_from_db()
        self.assertEqual(item.status, ItemStatus.EXECUTING)
        pool = ResourcePool.objects.get(pk=self.pool.pk)
        self.assertEqual(pool.reserved_hdd, 20)
        self.assertEqual(pool.used_hdd, 0)
