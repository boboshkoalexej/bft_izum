"""UI smoke checks for the real Django server; run with the project's test settings."""
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from portal.models import Demand, DemandItem, ItemStatus, Role, User


class Criterion8UITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_demo', verbosity=0)

    def login_as(self, role):
        user = User.objects.get(role=role)
        self.client.force_login(user)
        return user

    def test_real_queues_and_role_navigation(self):
        for role in Role.values:
            with self.subTest(role=role):
                self.login_as(role)
                response = self.client.get(reverse('dashboard'))
                self.assertContains(response, 'id="inbox"')
                self.assertContains(response, 'id="ui-search"')
                for item in response.context['inbox']:
                    route = 'item_execution' if role == Role.EXECUTOR else 'item_review'
                    self.assertContains(response, reverse(route, args=[item.demand_id, item.pk]))
                if role != Role.INITIATOR:
                    self.assertNotContains(response, 'href="'+reverse('request_create')+'"')

    def test_create_form_preserves_criterion5_contract(self):
        self.login_as(Role.INITIATOR)
        response = self.client.get(reverse('request_create'))
        for marker in ('id="request-prototype"', 'data-token=', 'id="inventory"',
                       'id="position-form"', 'id="preview"', 'id="submit-demand"',
                       'name="csrfmiddlewaretoken"', 'request_form.js'):
            self.assertContains(response, marker)

    def test_review_preserves_actions(self):
        user = self.login_as(Role.OWNER)
        item = DemandItem.objects.filter(owner=user, status=ItemStatus.REVIEW).first()
        self.assertIsNotNone(item)
        response = self.client.get(reverse('item_review', args=[item.demand_id,item.pk]))
        for marker in ('name="version"','name="stage"','name="comment"', 'value="agree"',
                       'value="return"', 'value="reject"', 'name="csrfmiddlewaretoken"'):
            self.assertContains(response, marker)

    def test_approval_cost_and_history(self):
        user = self.login_as(Role.APPROVER)
        item = DemandItem.objects.filter(approver=user, status=ItemStatus.APPROVAL).first()
        self.assertIsNotNone(item)
        response = self.client.get(reverse('item_review',args=[item.demand_id,item.pk]))
        self.assertContains(response,'Расчётная стоимость')
        self.assertContains(response,'value="approve"')
        detail = self.client.get(reverse('request_detail', args=[item.demand_id]))
        self.assertContains(detail,'История решений')
        self.assertContains(detail,'position-'+str(item.pk))

    def test_execution_initial_action_and_closed_plan(self):
        user = self.login_as(Role.EXECUTOR)
        item = DemandItem.objects.filter(executor=user, status=ItemStatus.APPROVED).first()
        self.assertIsNotNone(item)
        response = self.client.get(reverse('item_execution',args=[item.demand_id,item.pk]))
        self.assertContains(response,'value="start"')
        self.assertContains(response,'name="version"')
        done = DemandItem.objects.filter(executor=user, status=ItemStatus.CLOSED).first()
        self.assertIsNotNone(done)
        detail = self.client.get(reverse('request_detail',args=[done.demand_id]))
        self.assertContains(detail,'План и фактическое исполнение')
