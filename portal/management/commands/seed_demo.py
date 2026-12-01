from datetime import date, timedelta
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from portal.models import (
    CatalogItem,
    Category,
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
    help = 'Создаёт справочники, тарифы, пулы ВМ, 4 роли и 3 демонстрационные заявки.'

    @transaction.atomic
    def handle(self, *args, **options):
        dep_demo, _ = Department.objects.get_or_create(
            code='DEMO',
            defaults={'name': 'Демонстрационное подразделение'},
        )
        Department.objects.get_or_create(
            code='DIT',
            defaults={'name': 'Департамент информационных технологий'},
        )

        # 1. Пользователи всех 4 ролей
        users = {}
        role_specs = [
            ('initiator', Role.INITIATOR, 'Демо: Инициатор'),
            ('owner', Role.OWNER, 'Демо: Владелец ресурса'),
            ('approver', Role.APPROVER, 'Демо: Утверждающий'),
            ('executor', Role.EXECUTOR, 'Демо: Исполнитель'),
        ]
        for prefix, role, full_name in role_specs:
            email = f'{prefix}@demo.local'
            user = User.objects.filter(email=email).first()
            if user is None:
                user = User.objects.create_user(
                    email,
                    password='Demo-Only-2027!',
                    department=dep_demo,
                    full_name=full_name,
                    role=role,
                )
            users[role] = user

        # 2. Пулы ресурсов ВМ (включая остаток 5/32/200 и пул без данных NULL)
        pool_std, _ = ResourcePool.objects.update_or_create(
            name='Стендовый пул (остаток 5 / 32 / 200)',
            defaults={
                'total_vcpu': 100, 'used_vcpu': 95, 'reserved_vcpu': 0,
                'total_ram': 256, 'used_ram': 224, 'reserved_ram': 0,
                'total_hdd': 2000, 'used_hdd': 1800, 'reserved_hdd': 0,
            },
        )
        pool_main, _ = ResourcePool.objects.update_or_create(
            name='Основной пул ЦОД-1',
            defaults={
                'total_vcpu': 200, 'used_vcpu': 80, 'reserved_vcpu': 0,
                'total_ram': 512, 'used_ram': 128, 'reserved_ram': 0,
                'total_hdd': 2000, 'used_hdd': 500, 'reserved_hdd': 0,
            },
        )
        ResourcePool.objects.update_or_create(
            name='Пул без сведений о ёмкости (тест В-06)',
            defaults={
                'total_vcpu': None, 'used_vcpu': 0, 'reserved_vcpu': 0,
                'total_ram': None, 'used_ram': 0, 'reserved_ram': 0,
                'total_hdd': None, 'used_hdd': 0, 'reserved_hdd': 0,
            },
        )

        # 3. Действующий стендовый тариф ВМ (2/4/20 = 965.31 руб./мес.)
        tariff, _ = Tariff.objects.update_or_create(
            version='TEST-2027-v1',
            defaults={
                'vcpu_rate': Decimal('15.3420'),
                'ram_rate': Decimal('119.1310'),
                'hdd_rate': Decimal('22.9050'),
                'period': 'месяц',
                'valid_from': date(2027, 1, 1),
                'valid_to': None,
                'test': True,
                'active': True,
            },
        )

        # 4. Каталог оборудования и ПО (в реестре РФ и вне реестра РФ)
        hw_ok, _ = CatalogItem.objects.get_or_create(
            category=Category.EQUIPMENT,
            name='Ноутбук Aquarius Cmp NS685',
            defaults={
                'unit_price': Decimal('115000.00'),
                'price_period': 'разово',
                'in_registry': True,
                'active': True,
            },
        )
        CatalogItem.objects.get_or_create(
            category=Category.EQUIPMENT,
            name='Apple MacBook Pro 16 (вне реестра РФ)',
            defaults={
                'unit_price': Decimal('290000.00'),
                'price_period': 'разово',
                'in_registry': False,
                'active': True,
            },
        )
        sw_ok, _ = CatalogItem.objects.get_or_create(
            category=Category.SOFTWARE,
            name='МойОфис Стандартный (лицензия)',
            defaults={
                'unit_price': Decimal('12500.00'),
                'price_period': 'год',
                'in_registry': True,
                'active': True,
            },
        )
        sw_foreign, _ = CatalogItem.objects.get_or_create(
            category=Category.SOFTWARE,
            name='Figma Professional (вне реестра РФ)',
            defaults={
                'unit_price': Decimal('18000.00'),
                'price_period': 'год',
                'in_registry': False,
                'active': True,
            },
        )

        # 5. Правила маршрутизации
        for cat, p in (
            (Category.EQUIPMENT, None),
            (Category.SOFTWARE, None),
            (Category.VM, pool_std),
            (Category.VM, pool_main),
        ):
            RoutingRule.objects.get_or_create(
                category=cat,
                pool=p,
                defaults={
                    'owner': users[Role.OWNER],
                    'approver': users[Role.APPROVER],
                    'executor': users[Role.EXECUTOR],
                    'active': True,
                },
            )

        rates = (tariff.vcpu_rate, tariff.ram_rate, tariff.hdd_rate)

        # 6. Заявка DEMO-001: все 3 категории на согласовании у владельца ресурса
        d1, d1_created = Demand.objects.get_or_create(
            number='DEMO-001',
            defaults={
                'initiator': users[Role.INITIATOR],
                'department': dep_demo,
                'status': RequestStatus.PROCESSING,
            },
        )
        if d1_created:
            # Позиция 1: Оборудование
            i1_1 = DemandItem.objects.create(
                demand=d1, number=1, category=Category.EQUIPMENT,
                status=ItemStatus.REVIEW,
                owner=users[Role.OWNER], approver=users[Role.APPROVER], executor=users[Role.EXECUTOR],
            )
            r1_1 = Revision.objects.create(
                item=i1_1, number=1,
                justification='Рабочие места для новых аналитиков подразделения.',
                catalog_item=hw_ok, quantity=3, recipients='Иванов А., Смирнова Е., Козлов Д.', quarter=1,
                estimated_cost=Decimal('345000.00'), cost_period='разово',
                validation_status='Корректно', author=users[Role.INITIATOR],
            )
            i1_1.current_revision = r1_1
            i1_1.save(update_fields=['current_revision'])

            # Позиция 2: ВМ (эталон 2 / 4 / 20 = 965.31 руб./мес.)
            i1_2 = DemandItem.objects.create(
                demand=d1, number=2, category=Category.VM,
                status=ItemStatus.REVIEW, pool=pool_std,
                owner=users[Role.OWNER], approver=users[Role.APPROVER], executor=users[Role.EXECUTOR],
            )
            r1_2 = Revision.objects.create(
                item=i1_2, number=1,
                justification='Стендовая ВМ для тестирования интеграционного модуля.',
                vcpu=2, ram=4, hdd=20, volume_type='дополнительный',
                start_date=date(2027, 2, 1), end_date=date(2027, 12, 31),
                tariff=tariff, estimated_cost=monthly_cost((2, 4, 20), rates),
                cost_period='месяц', test_estimate=True,
                validation_status='Корректно', author=users[Role.INITIATOR],
            )
            i1_2.current_revision = r1_2
            i1_2.save(update_fields=['current_revision'])

            # Позиция 3: ПО
            i1_3 = DemandItem.objects.create(
                demand=d1, number=3, category=Category.SOFTWARE,
                status=ItemStatus.REVIEW,
                owner=users[Role.OWNER], approver=users[Role.APPROVER], executor=users[Role.EXECUTOR],
            )
            r1_3 = Revision.objects.create(
                item=i1_3, number=1,
                justification='Офисный пакет из отечественного реестра ПО.',
                catalog_item=sw_ok, quantity=5, recipients='Отдел системного анализа', quarter=2,
                operation='Закупка', estimated_cost=Decimal('62500.00'), cost_period='год',
                validation_status='Корректно', author=users[Role.INITIATOR],
            )
            i1_3.current_revision = r1_3
            i1_3.save(update_fields=['current_revision'])

            for it, rev in ((i1_1, r1_1), (i1_2, r1_2), (i1_3, r1_3)):
                History.objects.create(
                    item=it, revision=rev, user=users[Role.INITIATOR], role=Role.INITIATOR,
                    action='Подача заявки', from_status=ItemStatus.DRAFT, to_status=ItemStatus.REVIEW,
                    comment='Первичная подача многопозиционной заявки.',
                )

        # 7. Заявка DEMO-002: этап утверждения (дефицит ВМ + 2 редакции после возврата на доработку)
        d2, d2_created = Demand.objects.get_or_create(
            number='DEMO-002',
            defaults={
                'initiator': users[Role.INITIATOR],
                'department': dep_demo,
                'status': RequestStatus.PROCESSING,
            },
        )
        if d2_created:
            # Позиция 1: ВМ сверх остатка (6 vCPU при свободном остатке 5 vCPU)
            i2_1 = DemandItem.objects.create(
                demand=d2, number=1, category=Category.VM,
                status=ItemStatus.APPROVAL, pool=pool_std, over_capacity=True,
                owner=users[Role.OWNER], approver=users[Role.APPROVER], executor=users[Role.EXECUTOR],
            )
            r2_1 = Revision.objects.create(
                item=i2_1, number=1,
                justification='Нагрузочный стенд (запрос 6 vCPU при свободном остатке 5 vCPU).',
                vcpu=6, ram=4, hdd=20, volume_type='дополнительный',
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

            # Позиция 2: ПО с историей возврата на доработку и 2 редакциями
            i2_2 = DemandItem.objects.create(
                demand=d2, number=2, category=Category.SOFTWARE,
                status=ItemStatus.APPROVAL,
                owner=users[Role.OWNER], approver=users[Role.APPROVER], executor=users[Role.EXECUTOR],
            )
            r2_2_v1 = Revision.objects.create(
                item=i2_2, number=1,
                justification='Инструмент проектирования интерфейсов.',
                catalog_item=sw_foreign, quantity=5, recipients='Команда UI/UX', quarter=1,
                operation='Закупка', estimated_cost=Decimal('90000.00'), cost_period='год',
                validation_status='Предупреждение',
                validation_details={'В-05': 'Позиция отсутствует в отечественном реестре ПО.'},
                author=users[Role.INITIATOR],
            )
            r2_2_v2 = Revision.objects.create(
                item=i2_2, number=2,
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

        # 8. Заявка DEMO-003: полностью завершённый цикл с резервом и фактом исполнения
        d3, d3_created = Demand.objects.get_or_create(
            number='DEMO-003',
            defaults={
                'initiator': users[Role.INITIATOR],
                'department': dep_demo,
                'status': RequestStatus.COMPLETE,
            },
        )
        if d3_created:
            now = timezone.now()
            i3_1 = DemandItem.objects.create(
                demand=d3, number=1, category=Category.VM,
                status=ItemStatus.CLOSED, pool=pool_main,
                owner=users[Role.OWNER], approver=users[Role.APPROVER], executor=users[Role.EXECUTOR],
            )
            r3_1 = Revision.objects.create(
                item=i3_1, number=1,
                justification='Выделение ВМ для пилотного контура.',
                vcpu=2, ram=4, hdd=20, volume_type='дополнительный',
                start_date=date(2027, 1, 15), end_date=date(2027, 12, 31),
                tariff=tariff, estimated_cost=monthly_cost((2, 4, 20), rates),
                cost_period='месяц', test_estimate=True,
                validation_status='Корректно', author=users[Role.INITIATOR],
            )
            i3_1.current_revision = r3_1
            i3_1.approved_revision = r3_1
            i3_1.save(update_fields=['current_revision', 'approved_revision'])

            Reservation.objects.create(
                item=i3_1, pool=pool_main, revision=r3_1,
                vcpu=2, ram=4, hdd=20, status='Выделено',
            )
            Execution.objects.create(
                item=i3_1, approved_revision=r3_1, executor=users[Role.EXECUTOR],
                actual_vcpu=2, actual_ram=4, actual_hdd=20,
                actual_cost=monthly_cost((2, 4, 20), rates),
                comment='Виртуальная машина развёрнута в ЦОД-1 без отклонений.',
                executed_at=now - timedelta(hours=2),
                closed_at=now - timedelta(hours=1),
            )
            for act, f_st, t_st, actor_role, comm in [
                ('Подача заявки', ItemStatus.DRAFT, ItemStatus.REVIEW, Role.INITIATOR, 'Запрос на пилотную ВМ.'),
                ('Согласование', ItemStatus.REVIEW, ItemStatus.APPROVAL, Role.OWNER, 'Ресурсы в пуле ЦОД-1 подтверждены.'),
                ('Утверждение и резерв', ItemStatus.APPROVAL, ItemStatus.APPROVED, Role.APPROVER, 'Утверждено, создан резерв.'),
                ('Взятие в работу', ItemStatus.APPROVED, ItemStatus.EXECUTING, Role.EXECUTOR, 'Начато развёртывание ВМ.'),
                ('Фиксация исполнения', ItemStatus.EXECUTING, ItemStatus.DONE, Role.EXECUTOR, 'ВМ передана заказчику.'),
                ('Закрытие позиции', ItemStatus.DONE, ItemStatus.CLOSED, Role.EXECUTOR, 'Факт сверен с планом, позиция закрыта.'),
            ]:
                History.objects.create(
                    item=i3_1, revision=r3_1, user=users[actor_role], role=actor_role,
                    action=act, from_status=f_st, to_status=t_st, comment=comm,
                )

        self.stdout.write(self.style.SUCCESS('Демонстрационные данные (4 роли, 3 пула ВМ, тариф, каталог, DEMO-001..003) готовы.'))
