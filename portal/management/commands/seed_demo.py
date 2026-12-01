from datetime import date, timedelta
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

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
    RoutingRule,
    Tariff,
    User,
)
from portal.services.domain import monthly_cost


class Command(BaseCommand):
    help = 'Создаёт демонстрационные записи для всех 4 критериев; не перезаписывает существующих пользователей.'

    @transaction.atomic
    def handle(self, *args, **options):
        dep, _ = Department.objects.get_or_create(
            code='DEMO',
            defaults={'name': 'Демонстрационное подразделение'},
        )
        Department.objects.get_or_create(
            code='DIT',
            defaults={'name': 'Департамент информационных технологий'},
        )
        ConsumptionProfile.objects.get_or_create(
            department=dep,
            defaults={
                'vcpu': 4,
                'ram': 16,
                'hdd': 150,
                'source': 'Стендовый профиль из опросного листа 2027, лист 3, строка 5',
            },
        )

        # 1. Пользователи всех 4 ролей
        users = {}
        for prefix, role in [
            ('initiator', Role.INITIATOR),
            ('owner', Role.OWNER),
            ('approver', Role.APPROVER),
            ('executor', Role.EXECUTOR),
        ]:
            email = f'{prefix}@demo.local'
            user = User.objects.filter(email=email).first()
            if user is None:
                user = User.objects.create_user(
                    email,
                    password='Demo-Only-2027!',
                    department=dep,
                    full_name=f'Демо: {role}',
                    role=role,
                )
            users[role] = user

        # 2. Пулы ресурсов ВМ (включая остаток 5/32/200 и пул без данных NULL)
        pool, _ = ResourcePool.objects.get_or_create(
            name='Стендовый пул',
            defaults={
                'total_vcpu': 200, 'used_vcpu': 80,
                'total_ram': 512, 'used_ram': 128,
                'total_hdd': 2000, 'used_hdd': 500,
            },
        )
        pool_edu, _ = ResourcePool.objects.get_or_create(
            name='Учебный пул',
            defaults={'total_vcpu': 5, 'total_ram': 32, 'total_hdd': 200},
        )
        pool_unknown, _ = ResourcePool.objects.get_or_create(
            name='Пул без данных об остатке',
            defaults={'total_vcpu': None, 'total_ram': None, 'total_hdd': None},
        )
        execution_pool, _ = ResourcePool.objects.get_or_create(
            name='Учебный пул исполнения',
            defaults={
                'total_vcpu': 20, 'used_vcpu': 0, 'reserved_vcpu': 0,
                'total_ram': 64, 'used_ram': 0, 'reserved_ram': 0,
                'total_hdd': 500, 'used_hdd': 0, 'reserved_hdd': 0,
            },
        )

        # 3. Действующий тариф ВМ (2/4/20 = 965.31 руб./мес.)
        tariff, _ = Tariff.objects.get_or_create(
            version='DEMO-MONTH',
            defaults={
                'vcpu_rate': Decimal('15.3420'),
                'ram_rate': Decimal('119.1310'),
                'hdd_rate': Decimal('22.9050'),
                'period': 'месяц',
                'valid_from': date(2020, 1, 1),
                'test': True,
                'active': True,
            },
        )

        # 4. Каталог оборудования и ПО (в реестре РФ и вне реестра РФ)
        laptop, _ = CatalogItem.objects.get_or_create(
            category=Category.EQUIPMENT,
            name='Учебный ноутбук',
            defaults={'unit_price': Decimal('115000.00'), 'price_period': 'разово', 'in_registry': True},
        )
        CatalogItem.objects.get_or_create(
            category=Category.EQUIPMENT,
            name='Apple MacBook Pro 16 (вне реестра РФ)',
            defaults={'unit_price': Decimal('290000.00'), 'price_period': 'разово', 'in_registry': False},
        )
        sw_ok, _ = CatalogItem.objects.get_or_create(
            category=Category.SOFTWARE,
            name='Учебный редактор',
            defaults={'unit_price': Decimal('12500.00'), 'price_period': 'год', 'in_registry': True},
        )
        sw_foreign, _ = CatalogItem.objects.get_or_create(
            category=Category.SOFTWARE,
            name='Figma Professional (вне реестра РФ)',
            defaults={'unit_price': Decimal('18000.00'), 'price_period': 'год', 'in_registry': False},
        )

        # 5. Правила маршрутизации
        for extra_pool in (pool_edu, pool_unknown):
            RoutingRule.objects.get_or_create(
                category=Category.VM,
                pool=extra_pool,
                defaults={
                    'owner': users[Role.OWNER],
                    'approver': users[Role.APPROVER],
                    'executor': users[Role.EXECUTOR],
                },
            )
        for category in Category.values:
            RoutingRule.objects.get_or_create(
                category=category,
                pool=pool if category == Category.VM else None,
                defaults={
                    'owner': users[Role.OWNER],
                    'approver': users[Role.APPROVER],
                    'executor': users[Role.EXECUTOR],
                },
            )

        rates = (tariff.vcpu_rate, tariff.ram_rate, tariff.hdd_rate)

        # 6. Заявка DEMO-001 (этап согласования)
        demand, _ = Demand.objects.get_or_create(
            number='DEMO-001',
            defaults={
                'initiator': users[Role.INITIATOR],
                'department': dep,
                'status': RequestStatus.PROCESSING,
            },
        )
        for n, category, qty in [(1, Category.EQUIPMENT, 3), (2, Category.VM, 100), (3, Category.SOFTWARE, 5)]:
            item, created = DemandItem.objects.get_or_create(
                demand=demand,
                number=n,
                defaults={
                    'category': category,
                    'status': ItemStatus.REVIEW,
                    'pool': pool if category == Category.VM else None,
                    'owner': users[Role.OWNER],
                    'approver': users[Role.APPROVER],
                    'executor': users[Role.EXECUTOR],
                },
            )
            if created:
                rev = Revision.objects.create(
                    item=item,
                    number=1,
                    justification='Стендовая запись для проверки отображения, не прошедшая бизнес-валидацию.',
                    quantity=None if category == Category.VM else qty,
                    vcpu=qty if category == Category.VM else None,
                    author=users[Role.INITIATOR],
                )
                item.current_revision = rev
                item.save(update_fields=['current_revision'])

        # 7. Заявка DEMO-EXEC-001 (утверждена, с резервом ВМ для очереди исполнителя)
        execution_demand, _ = Demand.objects.get_or_create(
            number='DEMO-EXEC-001',
            defaults={
                'initiator': users[Role.INITIATOR],
                'department': dep,
                'status': RequestStatus.PROCESSING,
            },
        )
        demo_items = [
            {
                'number': 1, 'category': Category.EQUIPMENT, 'pool': None,
                'name': 'Учебный ноутбук', 'quantity': 3, 'catalog_item': laptop,
            },
            {
                'number': 2, 'category': Category.VM, 'pool': execution_pool,
                'name': 'Демонстрационная ВМ', 'vcpu': 2, 'ram': 4, 'hdd': 20,
            },
        ]
        for spec in demo_items:
            item, _ = DemandItem.objects.get_or_create(
                demand=execution_demand,
                number=spec['number'],
                defaults={
                    'category': spec['category'],
                    'status': ItemStatus.APPROVED,
                    'pool': spec['pool'],
                    'owner': users[Role.OWNER],
                    'approver': users[Role.APPROVER],
                    'executor': users[Role.EXECUTOR],
                },
            )
            revision = item.current_revision
            if revision is None:
                revision_data = {
                    'item': item,
                    'number': 1,
                    'justification': 'Демонстрационная позиция для проверки исполнения.',
                    'author': users[Role.INITIATOR],
                    'validation_status': 'Корректно',
                    'validation_details': {'warnings': []},
                }
                if spec['category'] == Category.VM:
                    vcpu, ram, hdd = spec['vcpu'], spec['ram'], spec['hdd']
                    revision_data.update({
                        'vcpu': vcpu, 'ram': ram, 'hdd': hdd,
                        'volume_type': 'Дополнительный',
                        'tariff': tariff,
                        'estimated_cost': monthly_cost((vcpu, ram, hdd), rates),
                        'cost_period': 'месяц',
                        'test_estimate': True,
                        'validation_details': {
                            'warnings': [],
                            'tariff_choice': 'auto',
                            'pool_name': execution_pool.name,
                        },
                    })
                else:
                    revision_data.update({
                        'requested_name': spec['name'],
                        'quantity': spec['quantity'],
                        'catalog_item': spec['catalog_item'],
                        'recipients': 'Демо-получатели',
                        'quarter': 1,
                    })
                revision = Revision.objects.create(**revision_data)
                item.current_revision = revision
                item.approved_revision = revision
                item.save(update_fields=['current_revision', 'approved_revision'])
                for user, role, action, before, after in [
                    (users[Role.INITIATOR], Role.INITIATOR, 'Подача заявки', ItemStatus.DRAFT, ItemStatus.REVIEW),
                    (users[Role.OWNER], Role.OWNER, 'Согласование', ItemStatus.REVIEW, ItemStatus.APPROVAL),
                    (users[Role.APPROVER], Role.APPROVER, 'Утверждение', ItemStatus.APPROVAL, ItemStatus.APPROVED),
                ]:
                    History.objects.create(
                        item=item, revision=revision, user=user, role=role,
                        action=action, from_status=before, to_status=after,
                        comment='Демонстрационное решение.',
                    )
            if spec['category'] == Category.VM and not Reservation.objects.filter(item=item).exists():
                reservation = Reservation.objects.create(
                    item=item, pool=execution_pool, revision=revision,
                    vcpu=spec['vcpu'], ram=spec['ram'], hdd=spec['hdd'], status='Зарезервировано',
                )
                execution_pool.reserved_vcpu += reservation.vcpu
                execution_pool.reserved_ram += reservation.ram
                execution_pool.reserved_hdd += reservation.hdd
                execution_pool.save(update_fields=['reserved_vcpu', 'reserved_ram', 'reserved_hdd', 'updated_at'])

        # 8. Заявка DEMO-002 (этап утверждения: дефицит ВМ + 2 редакции после возврата на доработку)
        d2, d2_created = Demand.objects.get_or_create(
            number='DEMO-002',
            defaults={
                'initiator': users[Role.INITIATOR],
                'department': dep,
                'status': RequestStatus.PROCESSING,
            },
        )
        if d2_created:
            i2_1 = DemandItem.objects.create(
                demand=d2, number=1, category=Category.VM,
                status=ItemStatus.APPROVAL, pool=pool_edu, over_capacity=True,
                owner=users[Role.OWNER], approver=users[Role.APPROVER], executor=users[Role.EXECUTOR],
            )
            r2_1 = Revision.objects.create(
                item=i2_1, number=1,
                justification='Нагрузочный стенд (запрос 6 vCPU при свободном остатке 5 vCPU).',
                vcpu=6, ram=4, hdd=20, volume_type='Дополнительный',
                start_date=date(2027, 3, 1), end_date=date(2027, 9, 30),
                tariff=tariff, estimated_cost=monthly_cost((6, 4, 20), rates),
                cost_period='месяц', test_estimate=True,
                validation_status='Предупреждение',
                deficit_details={'vcpu': 1},
                author=users[Role.INITIATOR],
            )
            i2_1.current_revision = r2_1
            i2_1.save(update_fields=['current_revision'])
            History.objects.create(
                item=i2_1, revision=r2_1, user=users[Role.INITIATOR], role=Role.INITIATOR,
                action='Подача заявки', from_status=ItemStatus.DRAFT, to_status=ItemStatus.REVIEW,
                comment='Подача позиции ВМ.',
            )
            History.objects.create(
                item=i2_1, revision=r2_1, user=users[Role.OWNER], role=Role.OWNER,
                action='Согласование с отметкой дефицита', from_status=ItemStatus.REVIEW, to_status=ItemStatus.APPROVAL,
                comment='Технически обосновано, но превышает остаток пула на 1 vCPU.',
            )

            i2_2 = DemandItem.objects.create(
                demand=d2, number=2, category=Category.SOFTWARE,
                status=ItemStatus.APPROVAL,
                owner=users[Role.OWNER], approver=users[Role.APPROVER], executor=users[Role.EXECUTOR],
            )
            r2_2_v1 = Revision.objects.create(
                item=i2_2, number=1,
                requested_name='Figma Professional (вне реестра РФ)',
                justification='Инструмент проектирования интерфейсов.',
                catalog_item=sw_foreign, quantity=5, recipients='Команда UI/UX', quarter=1,
                operation='Закупка', estimated_cost=Decimal('90000.00'), cost_period='год',
                validation_status='Предупреждение',
                validation_details={'В-05': 'Позиция отсутствует в отечественном реестре ПО.'},
                author=users[Role.INITIATOR],
            )
            r2_2_v2 = Revision.objects.create(
                item=i2_2, number=2,
                requested_name='Учебный редактор',
                justification='Заменено на отечественный аналог из реестра ПО по замечанию владельца.',
                catalog_item=sw_ok, quantity=5, recipients='Команда UI/UX', quarter=1,
                operation='Закупка', estimated_cost=Decimal('62500.00'), cost_period='год',
                validation_status='Корректно',
                author=users[Role.INITIATOR],
            )
            i2_2.current_revision = r2_2_v2
            i2_2.save(update_fields=['current_revision'])
            History.objects.create(
                item=i2_2, revision=r2_2_v1, user=users[Role.INITIATOR], role=Role.INITIATOR,
                action='Подача заявки', from_status=ItemStatus.DRAFT, to_status=ItemStatus.REVIEW,
                comment='Первичная подача (ред. 1).',
            )
            History.objects.create(
                item=i2_2, revision=r2_2_v1, user=users[Role.OWNER], role=Role.OWNER,
                action='Возврат на доработку', from_status=ItemStatus.REVIEW, to_status=ItemStatus.REVISION,
                comment='Выберите позицию из реестра отечественного ПО (правило В-05).',
            )
            History.objects.create(
                item=i2_2, revision=r2_2_v2, user=users[Role.INITIATOR], role=Role.INITIATOR,
                action='Повторная подача', from_status=ItemStatus.REVISION, to_status=ItemStatus.REVIEW,
                comment='Обновлена позиция каталога (ред. 2).',
            )
            History.objects.create(
                item=i2_2, revision=r2_2_v2, user=users[Role.OWNER], role=Role.OWNER,
                action='Согласование', from_status=ItemStatus.REVIEW, to_status=ItemStatus.APPROVAL,
                comment='Замечания устранены, позиция согласована.',
            )

        # 9. Заявка DEMO-003 (завершённый цикл с резервом и фактом исполнения)
        d3, d3_created = Demand.objects.get_or_create(
            number='DEMO-003',
            defaults={
                'initiator': users[Role.INITIATOR],
                'department': dep,
                'status': RequestStatus.COMPLETE,
            },
        )
        if d3_created:
            now = timezone.now()
            i3_1 = DemandItem.objects.create(
                demand=d3, number=1, category=Category.VM,
                status=ItemStatus.CLOSED, pool=pool,
                owner=users[Role.OWNER], approver=users[Role.APPROVER], executor=users[Role.EXECUTOR],
            )
            r3_1 = Revision.objects.create(
                item=i3_1, number=1,
                justification='Выделение ВМ для пилотного контура.',
                vcpu=2, ram=4, hdd=20, volume_type='Дополнительный',
                start_date=date(2027, 1, 15), end_date=date(2027, 12, 31),
                tariff=tariff, estimated_cost=monthly_cost((2, 4, 20), rates),
                cost_period='месяц', test_estimate=True,
                validation_status='Корректно', author=users[Role.INITIATOR],
            )
            i3_1.current_revision = r3_1
            i3_1.approved_revision = r3_1
            i3_1.save(update_fields=['current_revision', 'approved_revision'])

            Reservation.objects.create(
                item=i3_1, pool=pool, revision=r3_1,
                vcpu=2, ram=4, hdd=20, status='Выделено',
            )
            Execution.objects.create(
                item=i3_1, approved_revision=r3_1, executor=users[Role.EXECUTOR],
                actual_vcpu=2, actual_ram=4, actual_hdd=20,
                actual_cost=monthly_cost((2, 4, 20), rates),
                comment='Виртуальная машина развёрнута в ЦОД без отклонений.',
                executed_at=now - timedelta(hours=2),
                closed_at=now - timedelta(hours=1),
            )
            for act, f_st, t_st, actor_role, comm in [
                ('Подача заявки', ItemStatus.DRAFT, ItemStatus.REVIEW, Role.INITIATOR, 'Запрос на пилотную ВМ.'),
                ('Согласование', ItemStatus.REVIEW, ItemStatus.APPROVAL, Role.OWNER, 'Ресурсы подтверждены.'),
                ('Утверждение и резерв', ItemStatus.APPROVAL, ItemStatus.APPROVED, Role.APPROVER, 'Утверждено, создан резерв.'),
                ('Взятие в работу', ItemStatus.APPROVED, ItemStatus.EXECUTING, Role.EXECUTOR, 'Начато развёртывание ВМ.'),
                ('Фиксация исполнения', ItemStatus.EXECUTING, ItemStatus.DONE, Role.EXECUTOR, 'ВМ передана заказчику.'),
                ('Закрытие позиции', ItemStatus.DONE, ItemStatus.CLOSED, Role.EXECUTOR, 'Факт сверен с планом, позиция закрыта.'),
            ]:
                History.objects.create(
                    item=i3_1, revision=r3_1, user=users[actor_role], role=actor_role,
                    action=act, from_status=f_st, to_status=t_st, comment=comm,
                )

        self.stdout.write(self.style.SUCCESS('Демонстрационные записи готовы.'))
