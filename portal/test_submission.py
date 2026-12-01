import uuid
from decimal import Decimal
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from portal.models import (Demand, DemandItem, History, ItemStatus, ResourcePool, Revision,
                           User, Role, Tariff, RoutingRule, Category, CatalogItem, Reservation)


class SubmissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_demo', verbosity=0)
        cls.user = User.objects.get(role=Role.INITIATOR)
        cls.pool = ResourcePool.objects.get(name='Учебный пул')

    def setUp(self):
        self.client.force_login(self.user)
        self.url = reverse('request_create')
        self.token = str(uuid.uuid4())
        self.pc = dict(category='equipment', name='Ноутбук', quantity='3', quarter='2',
                       recipients='Инженеры', reason='Оснащение')
        self.vm = dict(category='vm', pool=str(self.pool.pk), vcpu='2', ram='4', hdd='20',
                       reason='Среда разработки')
        self.sw = dict(self.pc, category='software', name='Редактор', quantity='5', operation='renewal')

    def send(self, rows, action='submit'):
        return self.client.post(self.url, {'items': rows,'action': action,'token':self.token},
                                content_type='application/json')

    def test_mixed_request_and_replay(self):
        rows = [self.pc, self.vm, self.sw]
        first = self.send(rows)
        self.assertEqual(first.status_code, 201)
        demand = Demand.objects.get(number=first.json()['number'])
        self.assertEqual(demand.department, self.user.department)
        self.assertEqual(list(demand.items.order_by('number').values_list('status',flat=True)), [ItemStatus.REVIEW]*3)
        revision = demand.items.get(category=Category.VM).current_revision
        self.assertEqual(revision.estimated_cost, Decimal('965.31'))
        self.assertTrue(revision.test_estimate)
        self.assertEqual(demand.items.get(category=Category.SOFTWARE).current_revision.operation,'Продление')
        self.assertEqual(self.send(rows).json(), first.json())
        self.assertEqual(self.send([self.pc]).status_code,409)
        self.assertEqual(History.objects.filter(item__demand=demand).count(),3)
        self.assertEqual(Reservation.objects.filter(item__demand=demand).count(),0)
        self.assertContains(self.client.get(first.json()['url']), 'Ноутбук')

    def test_preview_is_read_only(self):
        d = Demand.objects.count()
        self.assertEqual(self.send([self.vm], 'preview').status_code,200)
        self.assertEqual(Demand.objects.count(),d)

    def test_atomic_validation_and_all_errors(self):
        before = [model.objects.count() for model in (Demand,DemandItem,Revision,History)]
        result = self.send([self.vm, dict(self.pc, quantity='0', recipients='  ',quarter='5'),
                           dict(self.sw,operation='другое')])
        self.assertEqual(result.status_code,422)
        self.assertEqual([(r['number'],set(r['fields'])) for r in result.json()['errors']],
                         [(2,{'quantity','recipients','quarter'}),(3,{'operation'})])
        self.assertEqual([model.objects.count() for model in (Demand,DemandItem,Revision,History)],before)
        self.assertEqual(self.send([self.vm,self.pc,self.sw]).status_code,201)

    def test_invalid_shapes_and_bounds(self):
        for row in ([], {}, dict(self.vm, vcpu=True),dict(self.vm,vcpu='-1'),dict(self.vm,ram='1.5'),
                    dict(self.vm, vcpu='0',ram='0',hdd='0'), dict(self.vm,vcpu='2147483648'),
                    dict(self.vm,start='2027-02-29'), dict(self.vm,start='2027-02-01',end='2027-01-01'),
                    dict(self.pc,reason=' '*2),dict(self.pc,name='A'*256),dict(self.pc, category=['vm'])):
            with self.subTest(row=row):
                self.assertEqual(self.send([row]).status_code,422)
        self.assertEqual(self.send([]).status_code,400)
        self.assertEqual(self.client.post(self.url,'{',content_type='application/json').status_code,400)

    def test_missing_and_ambiguous_route(self):
        route=RoutingRule.objects.get(category=Category.EQUIPMENT)
        route.active=False
        route.save()
        self.assertIn('route',self.send([self.pc]).json()['errors'][0]['fields'])
        route.active=True
        route.save()
        route.pk=None
        route.save()
        self.assertEqual(self.send([self.pc]).status_code,422)

    def test_reference_warnings_do_not_block_filing(self):
        CatalogItem.objects.create(category=Category.EQUIPMENT,name=self.pc['name'],in_registry=False)
        Tariff.objects.update(active=False)
        response=self.send([self.pc,dict(self.vm,vcpu='6')])
        demand=Demand.objects.get(number=response.json()['number'])
        vm=demand.items.get(number=2)
        self.assertTrue(vm.over_capacity)
        self.assertIsNone(vm.current_revision.estimated_cost)
        self.assertEqual(vm.current_revision.deficit_details['vcpu'],1)
        self.assertIn('запрещает',demand.items.get(number=1).current_revision.validation_details['warnings'][0])

    def test_untrusted_derived_fields_and_unknown_pool_balance(self):
        pool=ResourcePool.objects.get(name='Пул без данных об остатке')
        response=self.send([dict(self.vm,pool=str(pool.pk),estimated_cost='0',status='Утверждена',owner_id=-1)])
        item=Demand.objects.get(number=response.json()['number']).items.get()
        self.assertEqual(item.owner.role, Role.OWNER)
        self.assertEqual(item.status,ItemStatus.REVIEW)
        self.assertEqual(item.current_revision.estimated_cost,Decimal('965.31'))
        self.assertIn('Остаток не проверен',item.current_revision.validation_details['warnings'][0])

    def test_role_and_csrf(self):
        from django.test import Client
        client=Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.url,{},content_type='application/json').status_code,403)
        self.client.force_login(User.objects.get(role=Role.OWNER))
        self.assertEqual(self.send([self.pc]).status_code,403)

    def test_tariff_conflict_and_aggregate_shortage(self):
        tariff = Tariff.objects.get(version='DEMO-MONTH')
        tariff.pk = None
        tariff.version = 'SECOND'
        tariff.save()
        vm = dict(self.vm, vcpu='3')
        result = self.send([vm,vm], 'preview')
        self.assertEqual(result.status_code,200)
        warnings = result.json()['warnings']
        self.assertTrue(any('суммарный дефицит vcpu — 1' in w for w in warnings))
        self.assertTrue(any('месячной ставки' in w for w in warnings))
        demand=Demand.objects.get(number=self.send([vm]).json()['number'])
        self.assertIsNone(demand.items.get().current_revision.estimated_cost)

    def test_rollback_on_interrupted_write(self):
        from unittest.mock import patch
        from portal.services.submission import save_item
        def interrupted(demand, number, checked):
            if number == 2:
                raise RuntimeError('interrupted')
            save_item(demand,number,checked)
        counts=[m.objects.count() for m in (Demand,DemandItem,Revision,History)]
        with patch('portal.views.save_item',side_effect=interrupted), self.assertRaises(RuntimeError):
            self.send([self.vm,self.pc])
        self.assertEqual([m.objects.count() for m in (Demand,DemandItem,Revision,History)],counts)
        self.assertEqual(self.send([self.vm,self.pc]).status_code,201)

    def test_swapped_resources_are_preserved_without_double_counting(self):
        from portal.models import ConsumptionProfile
        vm = dict(self.vm, vcpu='150', ram='16', hdd='4')
        rows = [vm, dict(vm,ram='17'), dict(vm,vcpu='4',hdd='150')]
        result = self.send(rows)
        demand = Demand.objects.get(number=result.json()['number'])
        first, second, third = [item.current_revision for item in demand.items.order_by('number')]
        self.assertEqual((first.vcpu, first.ram, first.hdd),(150,16,4))
        self.assertEqual(first.estimated_cost, Decimal('4299.02'))
        self.assertEqual(third.estimated_cost, Decimal('5403.21'))
        for row, expected in [(first,True),(second,False),(third,False)]:
            self.assertEqual(any('перестановки' in w for w in row.validation_details['warnings']),expected)
        ConsumptionProfile.objects.all().delete()
        self.assertFalse(any('перестановки' in w for w in self.send([vm],'preview').json()['warnings']))

    def test_missing_capacity_only_affects_requested_dimension(self):
        self.pool.total_ram = None
        self.pool.save()
        result = self.send([dict(self.vm,vcpu='6'),dict(self.vm,ram='0',vcpu='5')])
        revisions = [i.current_revision for i in Demand.objects.get(number=result.json()['number']).items.order_by('number')]
        self.assertEqual(revisions[0].deficit_details, {'vcpu':1,'ram':None,'hdd':0})
        self.assertEqual(revisions[1].deficit_details['ram'],0)
        self.assertFalse(any('не проверен' in w for w in revisions[1].validation_details['warnings']))

    def test_shared_shortage_is_saved_for_contributors_only(self):
        rows=[dict(self.vm,vcpu='3'),dict(self.vm,vcpu='3'),dict(self.vm,vcpu='0'),self.pc]
        preview=self.send(rows,'preview').json()['warnings']
        result=self.send(rows)
        items=Demand.objects.get(number=result.json()['number']).items.order_by('number')
        for n, item in enumerate(items,1):
            details=item.current_revision.validation_details
            self.assertEqual(details.get('shared_deficit'),{'vcpu':1} if n<=2 else None)
            self.assertTrue(all(f'№{n}: {w}' in preview for w in details['warnings']))
        self.assertFalse(Reservation.objects.filter(item__demand=Demand.objects.get(number=result.json()['number'])).exists())

    def test_catalog_unknown_ambiguous_and_allowed(self):
        rows = [dict(self.sw,name='Figma (Editor)'),dict(self.pc,name='MacBook'),dict(self.pc,name='Учебный ноутбук')]
        for state in (True,False):
            CatalogItem.objects.create(category=Category.EQUIPMENT,name='MacBook',in_registry=state)
        result=self.send(rows)
        revisions=[i.current_revision for i in Demand.objects.get(number=result.json()['number']).items.order_by('number')]
        self.assertEqual([r.catalog_item_id is None for r in revisions],[True,True,False])
        self.assertEqual(revisions[2].validation_status,'Корректно')

    def test_unconfirmed_period_and_expired_rate(self):
        from datetime import date
        Tariff.objects.update(period='год')
        self.assertIn('период',self.send([self.vm],'preview').json()['warnings'][0])
        Tariff.objects.update(valid_to=date(2020,1,2))
        self.assertIn('отсутствует',self.send([self.vm],'preview').json()['warnings'][0])

    def test_known_zero_capacity_is_not_unknown(self):
        self.pool.total_vcpu=0
        self.pool.save()
        result=self.send([self.vm])
        revision=Demand.objects.get(number=result.json()['number']).items.get().current_revision
        self.assertEqual(revision.deficit_details['vcpu'],2)
        self.assertFalse(any('не проверен' in w for w in revision.validation_details['warnings']))

    def test_leading_zeroes_are_valid_for_integer_fields(self):
        response=self.send([dict(self.pc, quantity='000000000003')])
        self.assertEqual(response.status_code,201)
        item=Demand.objects.get(number=response.json()['number']).items.get()
        self.assertEqual(item.current_revision.quantity,3)
