"""Integration tests against the real submission endpoint (run with Django)."""
from decimal import Decimal
import uuid
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from portal.models import Demand, ResourcePool, User, Role, CatalogItem, Category, Reservation


class Criterion5IntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_demo', verbosity=0)
        cls.user = User.objects.get(role=Role.INITIATOR)
        cls.pool = ResourcePool.objects.get(name='Учебный пул')

    def setUp(self):
        self.client.force_login(self.user)
        self.token = str(uuid.uuid4())
        self.vm = dict(category='vm', pool=str(self.pool.pk), vcpu='2', ram='4', hdd='20', reason='Тест C5')
        self.pc = dict(category='equipment', name='Учебный ноутбук', quantity='3', quarter='2', recipients='ИТ', reason='Тест C5')
        self.sw = dict(self.pc,category='software',name='Учебный редактор',quantity='5',operation='purchase')

    def send(self, rows, action='preview'):
        return self.client.post(reverse('request_create'), {'token':self.token,'items':rows,'action':action},content_type='application/json')

    def test_preview_and_persist_costs(self):
        rows = [self.pc,self.vm,self.sw]
        before = Demand.objects.count()
        response = self.send(rows)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['totals_by_period'],{'разово':'345000.00','месяц':'965.31','год':'62500.00'})
        self.assertEqual(response.json()['unknown_cost_count'],0)
        self.assertEqual(Demand.objects.count(),before)
        response = self.send(rows,'submit')
        self.assertEqual(response.status_code,201)
        demand = Demand.objects.get(number=response.json()['number'])
        self.assertEqual([i.current_revision.estimated_cost for i in demand.items.order_by('number')],
                         [Decimal('345000'),Decimal('965.31'),Decimal('62500')])
        self.assertFalse(Reservation.objects.filter(item__demand=demand).exists())

    def test_unknown_catalog(self):
        response = self.send([dict(self.pc,name='Неизвестная позиция')])
        self.assertEqual(response.status_code,200)
        self.assertIsNone(response.json()['estimates'][0]['estimated_cost'])
        self.assertEqual(response.json()['unknown_cost_count'],1)
        self.assertEqual(response.json()['totals_by_period'],{})

    def test_missing_catalog_price(self):
        CatalogItem.objects.filter(category=Category.EQUIPMENT,name=self.pc['name']).update(unit_price=None)
        response = self.send([self.pc])
        self.assertEqual(response.status_code,200)
        self.assertIsNone(response.json()['estimates'][0]['estimated_cost'])

    def test_single_and_shared_deficit(self):
        response = self.send([dict(self.vm,vcpu='6')])
        self.assertEqual(response.status_code,200)
        row = response.json()['estimates'][0]
        self.assertEqual(row['estimated_cost'],'1026.68')
        self.assertEqual(row['available']['vcpu'],5)
        self.assertEqual(row['deficit']['vcpu'],1)
        rows = [dict(self.vm,vcpu='3'),dict(self.vm,vcpu='3')]
        response = self.send(rows)
        self.assertEqual(response.status_code,200)
        self.assertTrue(all(r['shared_deficit']['vcpu']==1 for r in response.json()['estimates']))
        response = self.send(rows,'submit')
        self.assertEqual(response.status_code,201)
        demand = Demand.objects.get(number=response.json()['number'])
        self.assertTrue(all(i.over_capacity for i in demand.items.all()))

    def test_unknown_capacity_preserved_with_shared_deficit(self):
        self.pool.total_ram=None
        self.pool.save(update_fields=['total_ram'])
        response=self.send([dict(self.vm,vcpu='3'),dict(self.vm,vcpu='3')])
        self.assertEqual(response.status_code,200)
        for row in response.json()['estimates']:
            self.assertIsNone(row['deficit']['ram'])
            self.assertEqual(row['shared_deficit']['vcpu'],1)
            self.assertEqual(row['validation_status'],'Не проверено')
