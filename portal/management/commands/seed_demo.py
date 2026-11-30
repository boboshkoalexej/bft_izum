from django.core.management.base import BaseCommand
from django.db import transaction
from portal.models import Department, User, Role, Category, Demand, DemandItem, Revision, RequestStatus, ItemStatus, ResourcePool, RoutingRule

class Command(BaseCommand):
    help = 'Создаёт демонстрационные записи; не перезаписывает существующих пользователей.'
    @transaction.atomic
    def handle(self, *args, **options):
        dep,_=Department.objects.get_or_create(code='DEMO',defaults={'name':'Демонстрационное подразделение'})
        users={}
        for prefix,role in [('initiator',Role.INITIATOR),('owner',Role.OWNER),('approver',Role.APPROVER),('executor',Role.EXECUTOR)]:
            email=f'{prefix}@demo.local'
            user=User.objects.filter(email=email).first()
            if user is None: user=User.objects.create_user(email,password='Demo-Only-2027!',department=dep,full_name=f'Демо: {role}',role=role)
            users[role]=user
        pool,_=ResourcePool.objects.get_or_create(name='Стендовый пул',defaults={'total_vcpu':200,'used_vcpu':80,'total_ram':512,'used_ram':128,'total_hdd':2000,'used_hdd':500})
        for category in Category.values:
            RoutingRule.objects.get_or_create(category=category,pool=pool if category==Category.VM else None,defaults={'owner':users[Role.OWNER],'approver':users[Role.APPROVER],'executor':users[Role.EXECUTOR]})
        demand,_=Demand.objects.get_or_create(number='DEMO-001',defaults={'initiator':users[Role.INITIATOR],'department':dep,'status':RequestStatus.PROCESSING})
        for n,category,qty in [(1,Category.EQUIPMENT,3),(2,Category.VM,100),(3,Category.SOFTWARE,5)]:
            item,created=DemandItem.objects.get_or_create(demand=demand,number=n,defaults={'category':category,'status':ItemStatus.REVIEW,'pool':pool if category==Category.VM else None,'owner':users[Role.OWNER],'approver':users[Role.APPROVER],'executor':users[Role.EXECUTOR]})
            if created:
                rev=Revision.objects.create(item=item,number=1,justification='Стендовая запись для проверки отображения, не прошедшая бизнес-валидацию.',quantity=None if category==Category.VM else qty,vcpu=qty if category==Category.VM else None,author=users[Role.INITIATOR])
                item.current_revision=rev; item.save(update_fields=['current_revision'])
        self.stdout.write(self.style.SUCCESS('Демонстрационные записи готовы.'))
