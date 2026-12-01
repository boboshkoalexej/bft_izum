import unittest
from decimal import Decimal
from portal.services.domain import monthly_cost, shortage, aggregate_status

class DomainChecks(unittest.TestCase):
    def test_cost(self):
        self.assertEqual(monthly_cost((2,4,20),('15.342','119.131','22.905')),Decimal('965.31'))
    def test_deficit(self):
        self.assertEqual(shortage((6,4,20),(10,32,200),(5,0,0),(0,0,0)),(1,0,0))
        self.assertEqual(shortage((5,4,20),(10,32,200),(5,0,0),(0,0,0)),(0,0,0))
    def test_unknown_pool(self):
        self.assertIsNone(shortage((6,4,20),(None,32,200),(5,0,0),(0,0,0)))
        self.assertEqual(shortage((0,4,0),(None,32,None),(0,0,0),(0,0,0)),(0,0,0))
    def test_aggregate(self):
        self.assertEqual(aggregate_status(['Закрыта','Отклонена']),'Завершена')
        self.assertEqual(aggregate_status(['Отклонена']),'Отклонена')
        self.assertEqual(aggregate_status(['Закрыта','На доработке']),'В обработке')
        self.assertEqual(aggregate_status(['Черновик']),'Черновик')
if __name__ == '__main__': unittest.main()
