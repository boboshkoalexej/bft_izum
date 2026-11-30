from django.test import TestCase
from django.urls import reverse
from portal.models import Department, User, Role, Demand, DemandItem, Category

class SkeletonTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        dep=Department.objects.create(code='T',name='Test')
        cls.a=User.objects.create_user('a@test.local','test-password',department=dep,full_name='A',role=Role.INITIATOR)
        cls.b=User.objects.create_user('b@test.local','test-password',department=dep,full_name='B',role=Role.INITIATOR)
        cls.owner=User.objects.create_user('owner@test.local','test-password',department=dep,full_name='Owner',role=Role.OWNER)
        cls.demand=Demand.objects.create(number='TEST-1',initiator=cls.a,department=dep)
        DemandItem.objects.create(demand=cls.demand,number=1,category=Category.VM,owner=cls.owner)
        DemandItem.objects.create(demand=cls.demand,number=2,category=Category.SOFTWARE)
    def test_health(self):
        self.assertEqual(self.client.get(reverse('health')).status_code,200)
    def test_login(self):
        self.assertTrue(self.client.login(email='a@test.local',password='test-password'))
        self.assertContains(self.client.get(reverse('dashboard')),'TEST-1')
    def test_anonymous_redirect(self):
        self.assertEqual(self.client.get(reverse('dashboard')).status_code,302)
    def test_other_initiator_denied(self):
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse('request_detail',args=[self.demand.pk])).status_code,404)
    def test_owner_only_assigned_items(self):
        self.client.force_login(self.owner)
        response=self.client.get(reverse('request_detail',args=[self.demand.pk]))
        self.assertEqual(response.status_code,200)
        self.assertEqual(list(response.context['items'].values_list('number',flat=True)),[1])

    def test_create_prototype_initiator(self):
        self.client.force_login(self.a)
        self.assertContains(self.client.get(reverse('request_create')), 'Создание заявки')
    def test_create_prototype_other_role(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse('request_create')).status_code,403)
    def test_create_prototype_no_post(self):
        self.client.force_login(self.a)
        self.assertEqual(self.client.post(reverse('request_create')).status_code,405)
