from decimal import Decimal
from types import SimpleNamespace as NS
from unittest import TestCase
from portal.services.costing import catalog_estimate, preview_estimates, mark_shared_warning, has_deficit

class CostingTests(TestCase):
    def catalog(self, price='12500.00', period='год'):
        return NS(unit_price=price, price_period=period)
    def test_equipment(self):
        fields, warning = catalog_estimate(self.catalog('115000.00','разово'),3)
        self.assertEqual(fields['estimated_cost'], Decimal('345000.00'))
        self.assertTrue(fields['test_estimate']); self.assertFalse(warning)
    def test_software(self):
        self.assertEqual(catalog_estimate(self.catalog(),5)[0]['estimated_cost'],Decimal('62500.00'))
    def test_missing_price(self):
        self.assertEqual(catalog_estimate(self.catalog(None),3)[0],{})
    def test_missing_period(self):
        self.assertEqual(catalog_estimate(self.catalog(period=''),3)[0],{})
    def test_zero_is_known(self):
        self.assertEqual(catalog_estimate(self.catalog('0'),1)[0]['estimated_cost'],0)
    def test_invalid_price(self):
        for p in ('NaN','Infinity','-1','abc'):
            self.assertEqual(catalog_estimate(self.catalog(p),1)[0],{})
    def test_overflow(self):
        self.assertEqual(catalog_estimate(self.catalog('999999999999.99'),2)[0],{})
    def test_bad_quantity(self):
        for q in (0,-1,True,None,'2'):
            self.assertEqual(catalog_estimate(self.catalog(),q)[0],{})
    def test_shared_and_unknown(self):
        row={'vcpu':2,'deficit_details':{'vcpu':None},'validation_details':{'shared_deficit':{'ram':1}}}
        mark_shared_warning(row); self.assertEqual(row['validation_status'],'Не проверено')
        self.assertTrue(has_deficit(row))
    def test_no_deficit_unknown(self):
        self.assertFalse(has_deficit({'deficit_details':{'vcpu':None,'ram':0}}))
    def test_totals_separate_periods_and_unknown(self):
        rows=[('VM',None,None,{'estimated_cost':Decimal('965.31'),'cost_period':'месяц'}),
              ('ПО',None,None,{'estimated_cost':Decimal('62500'),'cost_period':'год'}),
              ('equipment',None,None,{}),('equipment',None,None,{'estimated_cost':Decimal('345000'),'cost_period':'разово'})]
        result=preview_estimates(rows)
        self.assertEqual(result['totals_by_period'],{'разово':'345000.00','месяц':'965.31','год':'62500.00'})
        self.assertEqual(result['unknown_cost_count'],1)
        self.assertIsNone(result['estimates'][2]['estimated_cost'])
    def test_live_balance_and_deficit(self):
        p=NS(name='Учебный',total_vcpu=10,used_vcpu=4,reserved_vcpu=1,total_ram=None,used_ram=0,reserved_ram=0,total_hdd=200,used_hdd=0,reserved_hdd=0)
        r=preview_estimates([('VM',p,None,{'vcpu':6,'ram':1,'hdd':20,'deficit_details':{'vcpu':1,'ram':None},'validation_details':{'shared_deficit':{'vcpu':2}}})])['estimates'][0]
        self.assertEqual(r['available'],{'vcpu':5,'ram':None,'hdd':200});self.assertEqual(r['deficit']['vcpu'],1);self.assertIsNone(r['deficit']['ram'])
        self.assertEqual(r['shared_deficit'],{'vcpu':2})
