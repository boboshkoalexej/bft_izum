from django.db import migrations, models

class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(name='Department', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('code', models.CharField(max_length=32, unique=True, db_column='код')),
            ('name', models.CharField(max_length=255, db_column='название'))
        ], options={'db_table': 'подразделения'}),
        migrations.CreateModel(name='User', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('last_login', models.DateTimeField(blank=True, null=True, verbose_name='last login')),
            ('department', models.ForeignKey('portal.department', on_delete=models.PROTECT, db_column='подразделение_id')),
            ('full_name', models.CharField(max_length=255, db_column='фио')),
            ('email', models.EmailField(max_length=255, unique=True)),
            ('password', models.CharField(max_length=255, db_column='хэш_пароля')),
            ('role', models.CharField(max_length=32, choices=[('Инициатор', 'Инициатор'), ('Владелец ресурса', 'Владелец ресурса'), ('Утверждающий', 'Утверждающий'), ('Исполнитель', 'Исполнитель')], db_column='роль')),
            ('is_active', models.BooleanField(default=True, db_column='активен')),
            ('created_at', models.DateTimeField(auto_now_add=True, db_column='создан_в'))
        ], options={'db_table': 'пользователи'}),
        migrations.CreateModel(name='ResourcePool', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('name', models.CharField(max_length=255, unique=True, db_column='название')),
            ('total_vcpu', models.PositiveIntegerField(null=True, db_column='всего_vcpu')),
            ('used_vcpu', models.PositiveIntegerField(default=0, db_column='занято_vcpu')),
            ('reserved_vcpu', models.PositiveIntegerField(default=0, db_column='резерв_vcpu')),
            ('total_ram', models.PositiveIntegerField(null=True, db_column='всего_ram_гб')),
            ('used_ram', models.PositiveIntegerField(default=0, db_column='занято_ram_гб')),
            ('reserved_ram', models.PositiveIntegerField(default=0, db_column='резерв_ram_гб')),
            ('total_hdd', models.PositiveIntegerField(null=True, db_column='всего_hdd_гб')),
            ('used_hdd', models.PositiveIntegerField(default=0, db_column='занято_hdd_гб')),
            ('reserved_hdd', models.PositiveIntegerField(default=0, db_column='резерв_hdd_гб')),
            ('updated_at', models.DateTimeField(auto_now=True, db_column='обновлен_в'))
        ], options={'db_table': 'пулы_ресурсов', 'constraints': [models.CheckConstraint(condition=models.Q(**{f'total_{r}__isnull': True}) | models.Q(**{f'total_{r}__gte': models.F(f'used_{r}') + models.F(f'reserved_{r}')}), name=f'pool_capacity_{r}') for r in ('vcpu', 'ram', 'hdd')]}),
        migrations.CreateModel(name='RoutingRule', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('category', models.CharField(max_length=32, choices=[('Оборудование', 'Оборудование'), ('ПО', 'ПО'), ('Виртуализация', 'Виртуализация')], db_column='категория')),
            ('pool', models.ForeignKey('portal.resourcepool', null=True, blank=True, on_delete=models.PROTECT, db_column='пул_id')),
            ('owner', models.ForeignKey('portal.user', on_delete=models.PROTECT, related_name='+', db_column='владелец_ресурса_id')),
            ('approver', models.ForeignKey('portal.user', on_delete=models.PROTECT, related_name='+', db_column='утверждающий_id')),
            ('executor', models.ForeignKey('portal.user', on_delete=models.PROTECT, related_name='+', db_column='исполнитель_id')),
            ('active', models.BooleanField(default=True, db_column='активно'))
        ], options={'db_table': 'правила_маршрутизации'}),
        migrations.CreateModel(name='CatalogItem', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('category', models.CharField(max_length=32, choices=[('Оборудование', 'Оборудование'), ('ПО', 'ПО'), ('Виртуализация', 'Виртуализация')], db_column='категория')),
            ('name', models.CharField(max_length=255, db_column='название')),
            ('unit_price', models.DecimalField(max_digits=14, decimal_places=2, null=True, db_column='цена_за_единицу')),
            ('price_period', models.CharField(max_length=32, blank=True, db_column='период_цены')),
            ('in_registry', models.BooleanField(null=True, db_column='в_отечественном_реестре')),
            ('active', models.BooleanField(default=True, db_column='активна'))
        ], options={'db_table': 'каталог_позиций'}),
        migrations.CreateModel(name='Tariff', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('version', models.CharField(max_length=64, unique=True, db_column='код_версии')),
            ('vcpu_rate', models.DecimalField(max_digits=14, decimal_places=4, db_column='ставка_vcpu')),
            ('ram_rate', models.DecimalField(max_digits=14, decimal_places=4, db_column='ставка_ram_гб')),
            ('hdd_rate', models.DecimalField(max_digits=14, decimal_places=4, db_column='ставка_hdd_гб')),
            ('period', models.CharField(max_length=32, db_column='период')),
            ('valid_from', models.DateField(db_column='действует_с')),
            ('valid_to', models.DateField(null=True, db_column='действует_по')),
            ('test', models.BooleanField(default=True, db_column='тестовый')),
            ('active', models.BooleanField(default=True, db_column='активен'))
        ], options={'db_table': 'тарифы'}),
        migrations.CreateModel(name='Demand', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('number', models.CharField(max_length=32, unique=True, db_column='номер_заявки')),
            ('initiator', models.ForeignKey('portal.user', on_delete=models.PROTECT, db_column='инициатор_id')),
            ('department', models.ForeignKey('portal.department', on_delete=models.PROTECT, db_column='подразделение_id')),
            ('status', models.CharField(max_length=32, choices=[('Черновик', 'Черновик'), ('В обработке', 'В обработке'), ('Завершена', 'Завершена'), ('Отклонена', 'Отклонена')], default='Черновик', db_column='общий_статус')),
            ('created_at', models.DateTimeField(auto_now_add=True, db_column='создана_в')),
            ('updated_at', models.DateTimeField(auto_now=True, db_column='обновлена_в'))
        ], options={'db_table': 'заявки'}),
        migrations.CreateModel(name='DemandItem', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('demand', models.ForeignKey('portal.demand', on_delete=models.CASCADE, related_name='items', db_column='заявка_id')),
            ('number', models.PositiveIntegerField(db_column='номер_позиции')),
            ('category', models.CharField(max_length=32, choices=[('Оборудование', 'Оборудование'), ('ПО', 'ПО'), ('Виртуализация', 'Виртуализация')], db_column='категория')),
            ('status', models.CharField(max_length=32, choices=[('Черновик', 'Черновик'), ('На согласовании', 'На согласовании'), ('На доработке', 'На доработке'), ('На утверждении', 'На утверждении'), ('Утверждена', 'Утверждена'), ('В исполнении', 'В исполнении'), ('Исполнена', 'Исполнена'), ('Закрыта', 'Закрыта'), ('Отклонена', 'Отклонена')], default='Черновик', db_column='статус')),
            ('pool', models.ForeignKey('portal.resourcepool', null=True, on_delete=models.PROTECT, db_column='пул_id')),
            ('owner', models.ForeignKey('portal.user', null=True, on_delete=models.PROTECT, related_name='+', db_column='владелец_ресурса_id')),
            ('approver', models.ForeignKey('portal.user', null=True, on_delete=models.PROTECT, related_name='+', db_column='утверждающий_id')),
            ('executor', models.ForeignKey('portal.user', null=True, on_delete=models.PROTECT, related_name='+', db_column='исполнитель_id')),
            ('over_capacity', models.BooleanField(default=False, db_column='сверх_остатка')),
            ('created_at', models.DateTimeField(auto_now_add=True, db_column='создана_в')),
            ('updated_at', models.DateTimeField(auto_now=True, db_column='обновлена_в'))
        ], options={'db_table': 'позиции_заявки', 'constraints': [models.UniqueConstraint(fields=['demand', 'number'], name='uq_demand_item')]}),
        migrations.CreateModel(name='Revision', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('item', models.ForeignKey('portal.demanditem', on_delete=models.PROTECT, related_name='revisions', db_column='позиция_id')),
            ('number', models.PositiveIntegerField(db_column='номер_редакции')),
            ('justification', models.TextField(db_column='обоснование')),
            ('catalog_item', models.ForeignKey('portal.catalogitem', null=True, on_delete=models.PROTECT, db_column='позиция_каталога_id')),
            ('quantity', models.PositiveIntegerField(null=True, db_column='количество')),
            ('recipients', models.TextField(blank=True, db_column='получатели')),
            ('quarter', models.PositiveSmallIntegerField(null=True, db_column='квартал')),
            ('operation', models.CharField(max_length=32, blank=True, db_column='тип_операции')),
            ('vcpu', models.PositiveIntegerField(null=True)),
            ('ram', models.PositiveIntegerField(null=True, db_column='ram_гб')),
            ('hdd', models.PositiveIntegerField(null=True, db_column='hdd_гб')),
            ('volume_type', models.CharField(max_length=32, blank=True, db_column='тип_объема')),
            ('start_date', models.DateField(null=True, db_column='дата_начала_проекта')),
            ('end_date', models.DateField(null=True, db_column='дата_окончания_проекта')),
            ('tariff', models.ForeignKey('portal.tariff', null=True, on_delete=models.PROTECT, db_column='тариф_id')),
            ('estimated_cost', models.DecimalField(max_digits=14, decimal_places=2, null=True, db_column='расчетная_стоимость')),
            ('cost_period', models.CharField(max_length=32, blank=True, db_column='период_стоимости')),
            ('test_estimate', models.BooleanField(default=False, db_column='тестовая_оценка')),
            ('validation_status', models.CharField(max_length=32, default='Не проверено', db_column='статус_проверки')),
            ('validation_details', models.JSONField(default=dict, db_column='детали_проверки')),
            ('deficit_details', models.JSONField(default=dict, db_column='детали_дефицита')),
            ('author', models.ForeignKey('portal.user', on_delete=models.PROTECT, db_column='автор_id')),
            ('created_at', models.DateTimeField(auto_now_add=True, db_column='создана_в'))
        ], options={'db_table': 'редакции_позиций', 'constraints': [models.UniqueConstraint(fields=['item', 'number'], name='uq_item_revision'), models.CheckConstraint(condition=models.Q(quantity__isnull=True) | models.Q(quantity__gt=0), name='revision_quantity'), models.CheckConstraint(condition=models.Q(quarter__isnull=True) | models.Q(quarter__range=(1, 4)), name='revision_quarter'), models.CheckConstraint(condition=models.Q(start_date__isnull=True) | models.Q(end_date__isnull=True) | models.Q(end_date__gte=models.F('start_date')), name='revision_dates'), models.CheckConstraint(condition=models.Q(estimated_cost__isnull=True) | models.Q(estimated_cost__gte=0), name='revision_cost')]}),
        migrations.AddField(model_name='demanditem', name='current_revision', field=models.ForeignKey('portal.revision', null=True, on_delete=models.PROTECT, related_name='+', db_column='текущая_редакция_id')),
        migrations.AddField(model_name='demanditem', name='approved_revision', field=models.ForeignKey('portal.revision', null=True, on_delete=models.PROTECT, related_name='+', db_column='утвержденная_редакция_id')),
        migrations.CreateModel(name='Reservation', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('item', models.OneToOneField('portal.demanditem', on_delete=models.PROTECT, db_column='позиция_id')),
            ('pool', models.ForeignKey('portal.resourcepool', on_delete=models.PROTECT, db_column='пул_id')),
            ('revision', models.ForeignKey('portal.revision', on_delete=models.PROTECT, db_column='редакция_id')),
            ('vcpu', models.PositiveIntegerField(default=0)),
            ('ram', models.PositiveIntegerField(default=0, db_column='ram_гб')),
            ('hdd', models.PositiveIntegerField(default=0, db_column='hdd_гб')),
            ('status', models.CharField(max_length=32, choices=[(x, x) for x in ('Зарезервировано', 'Выделено', 'Освобождено')], db_column='статус')),
            ('created_at', models.DateTimeField(auto_now_add=True, db_column='создан_в')),
            ('updated_at', models.DateTimeField(auto_now=True, db_column='обновлен_в'))
        ], options={'db_table': 'резервы_вм'}),
        migrations.CreateModel(name='History', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('item', models.ForeignKey('portal.demanditem', on_delete=models.PROTECT, db_column='позиция_id')),
            ('revision', models.ForeignKey('portal.revision', on_delete=models.PROTECT, db_column='редакция_id')),
            ('user', models.ForeignKey('portal.user', on_delete=models.PROTECT, db_column='пользователь_id')),
            ('role', models.CharField(max_length=32, choices=[('Инициатор', 'Инициатор'), ('Владелец ресурса', 'Владелец ресурса'), ('Утверждающий', 'Утверждающий'), ('Исполнитель', 'Исполнитель')], db_column='роль_пользователя')),
            ('action', models.CharField(max_length=64, db_column='действие')),
            ('from_status', models.CharField(max_length=64, blank=True, db_column='из_статуса')),
            ('to_status', models.CharField(max_length=64, db_column='в_статус')),
            ('comment', models.TextField(blank=True, db_column='комментарий')),
            ('created_at', models.DateTimeField(auto_now_add=True, db_column='создана_в'))
        ], options={'db_table': 'история_изменений', 'indexes': [models.Index(fields=['item', 'created_at'], name='idx_history_item_time')]}),
        migrations.CreateModel(name='Execution', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('item', models.OneToOneField('portal.demanditem', on_delete=models.PROTECT, db_column='позиция_id')),
            ('approved_revision', models.ForeignKey('portal.revision', on_delete=models.PROTECT, db_column='утвержденная_редакция_id')),
            ('executor', models.ForeignKey('portal.user', on_delete=models.PROTECT, db_column='исполнитель_id')),
            ('actual_quantity', models.PositiveIntegerField(null=True, db_column='факт_количество')),
            ('actual_vcpu', models.PositiveIntegerField(null=True, db_column='факт_vcpu')),
            ('actual_ram', models.PositiveIntegerField(null=True, db_column='факт_ram_гб')),
            ('actual_hdd', models.PositiveIntegerField(null=True, db_column='факт_hdd_гб')),
            ('actual_cost', models.DecimalField(max_digits=14, decimal_places=2, null=True, db_column='факт_стоимость')),
            ('deviation_reason', models.TextField(blank=True, db_column='причина_отклонения')),
            ('comment', models.TextField(blank=True, db_column='комментарий_исполнения')),
            ('executed_at', models.DateTimeField(null=True, db_column='исполнена_в')),
            ('closed_at', models.DateTimeField(null=True, db_column='закрыта_в'))
        ], options={'db_table': 'исполнение_позиций'})
    ]
