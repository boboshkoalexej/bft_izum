from django.db import models
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager

class Role(models.TextChoices):
    INITIATOR = 'Инициатор', 'Инициатор'
    OWNER = 'Владелец ресурса', 'Владелец ресурса'
    APPROVER = 'Утверждающий', 'Утверждающий'
    EXECUTOR = 'Исполнитель', 'Исполнитель'

class Category(models.TextChoices):
    EQUIPMENT = 'Оборудование', 'Оборудование'
    SOFTWARE = 'ПО', 'ПО'
    VM = 'Виртуализация', 'Виртуализация'

class ItemStatus(models.TextChoices):
    DRAFT = 'Черновик', 'Черновик'
    REVIEW = 'На согласовании', 'На согласовании'
    REVISION = 'На доработке', 'На доработке'
    APPROVAL = 'На утверждении', 'На утверждении'
    APPROVED = 'Утверждена', 'Утверждена'
    EXECUTING = 'В исполнении', 'В исполнении'
    DONE = 'Исполнена', 'Исполнена'
    CLOSED = 'Закрыта', 'Закрыта'
    REJECTED = 'Отклонена', 'Отклонена'

class RequestStatus(models.TextChoices):
    DRAFT = 'Черновик', 'Черновик'
    PROCESSING = 'В обработке', 'В обработке'
    COMPLETE = 'Завершена', 'Завершена'
    REJECTED = 'Отклонена', 'Отклонена'

class Department(models.Model):
    code = models.CharField(max_length=32,unique=True,db_column='код')
    name = models.CharField(max_length=255,db_column='название')
    class Meta: db_table = 'подразделения'
    def __str__(self): return self.name

class UserManager(BaseUserManager):
    def create_user(self,email,password=None,**extra):
        if not email: raise ValueError('Email обязателен')
        user=self.model(email=self.normalize_email(email),**extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

class User(AbstractBaseUser):
    department = models.ForeignKey(Department,on_delete=models.PROTECT,db_column='подразделение_id')
    full_name = models.CharField(max_length=255,db_column='фио')
    email = models.EmailField(max_length=255,unique=True)
    password = models.CharField(max_length=255,db_column='хэш_пароля')
    role = models.CharField(max_length=32,choices=Role.choices,db_column='роль')
    is_active = models.BooleanField(default=True,db_column='активен')
    created_at = models.DateTimeField(auto_now_add=True,db_column='создан_в')
    objects = UserManager()
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['department','full_name','role']
    class Meta: db_table = 'пользователи'
    def __str__(self): return self.full_name

class ResourcePool(models.Model):
    name = models.CharField(max_length=255,unique=True,db_column='название')
    total_vcpu = models.PositiveIntegerField(null=True,db_column='всего_vcpu')
    used_vcpu = models.PositiveIntegerField(default=0,db_column='занято_vcpu')
    reserved_vcpu = models.PositiveIntegerField(default=0,db_column='резерв_vcpu')
    total_ram = models.PositiveIntegerField(null=True,db_column='всего_ram_гб')
    used_ram = models.PositiveIntegerField(default=0,db_column='занято_ram_гб')
    reserved_ram = models.PositiveIntegerField(default=0,db_column='резерв_ram_гб')
    total_hdd = models.PositiveIntegerField(null=True,db_column='всего_hdd_гб')
    used_hdd = models.PositiveIntegerField(default=0,db_column='занято_hdd_гб')
    reserved_hdd = models.PositiveIntegerField(default=0,db_column='резерв_hdd_гб')
    updated_at = models.DateTimeField(auto_now=True,db_column='обновлен_в')
    class Meta:
        db_table = 'пулы_ресурсов'
        constraints = [models.CheckConstraint(condition=models.Q(**{f'total_{r}__isnull':True}) | models.Q(**{f'total_{r}__gte':models.F(f'used_{r}')+models.F(f'reserved_{r}')}),name=f'pool_capacity_{r}') for r in ('vcpu','ram','hdd')]

class ConsumptionProfile(models.Model):
    """Reference consumption from the survey, independent of pool capacity."""
    department = models.OneToOneField(Department, on_delete=models.CASCADE)
    vcpu = models.DecimalField(max_digits=20, decimal_places=6)
    ram = models.DecimalField(max_digits=20, decimal_places=6)
    hdd = models.DecimalField(max_digits=20, decimal_places=6)
    source = models.CharField(max_length=255)


class RoutingRule(models.Model):
    category = models.CharField(max_length=32,choices=Category.choices,db_column='категория')
    pool = models.ForeignKey(ResourcePool,null=True,blank=True,on_delete=models.PROTECT,db_column='пул_id')
    owner = models.ForeignKey(User,on_delete=models.PROTECT,related_name='+',db_column='владелец_ресурса_id')
    approver = models.ForeignKey(User,on_delete=models.PROTECT,related_name='+',db_column='утверждающий_id')
    executor = models.ForeignKey(User,on_delete=models.PROTECT,related_name='+',db_column='исполнитель_id')
    active = models.BooleanField(default=True,db_column='активно')
    class Meta: db_table = 'правила_маршрутизации'

class CatalogItem(models.Model):
    category = models.CharField(max_length=32,choices=Category.choices,db_column='категория')
    name = models.CharField(max_length=255,db_column='название')
    unit_price = models.DecimalField(max_digits=14,decimal_places=2,null=True,db_column='цена_за_единицу')
    price_period = models.CharField(max_length=32,blank=True,db_column='период_цены')
    in_registry = models.BooleanField(null=True,db_column='в_отечественном_реестре')
    active = models.BooleanField(default=True,db_column='активна')
    class Meta: db_table = 'каталог_позиций'

class Tariff(models.Model):
    version = models.CharField(max_length=64,unique=True,db_column='код_версии')
    vcpu_rate = models.DecimalField(max_digits=14,decimal_places=4,db_column='ставка_vcpu')
    ram_rate = models.DecimalField(max_digits=14,decimal_places=4,db_column='ставка_ram_гб')
    hdd_rate = models.DecimalField(max_digits=14,decimal_places=4,db_column='ставка_hdd_гб')
    period = models.CharField(max_length=32,db_column='период')
    valid_from = models.DateField(db_column='действует_с')
    valid_to = models.DateField(null=True,db_column='действует_по')
    test = models.BooleanField(default=True,db_column='тестовый')
    active = models.BooleanField(default=True,db_column='активен')
    class Meta: db_table = 'тарифы'

class Demand(models.Model):
    submission_key = models.UUIDField(null=True, unique=True)
    submission_digest = models.CharField(max_length=64, blank=True)
    number = models.CharField(max_length=32,unique=True,db_column='номер_заявки')
    initiator = models.ForeignKey(User,on_delete=models.PROTECT,db_column='инициатор_id')
    department = models.ForeignKey(Department,on_delete=models.PROTECT,db_column='подразделение_id')
    status = models.CharField(max_length=32,choices=RequestStatus.choices,default=RequestStatus.DRAFT,db_column='общий_статус')
    created_at = models.DateTimeField(auto_now_add=True,db_column='создана_в')
    updated_at = models.DateTimeField(auto_now=True,db_column='обновлена_в')
    class Meta: db_table = 'заявки'

class DemandItem(models.Model):
    demand = models.ForeignKey(Demand,on_delete=models.CASCADE,related_name='items',db_column='заявка_id')
    number = models.PositiveIntegerField(db_column='номер_позиции')
    category = models.CharField(max_length=32,choices=Category.choices,db_column='категория')
    status = models.CharField(max_length=32,choices=ItemStatus.choices,default=ItemStatus.DRAFT,db_column='статус')
    current_revision = models.ForeignKey('Revision',null=True,on_delete=models.PROTECT,related_name='+',db_column='текущая_редакция_id')
    approved_revision = models.ForeignKey('Revision',null=True,on_delete=models.PROTECT,related_name='+',db_column='утвержденная_редакция_id')
    pool = models.ForeignKey(ResourcePool,null=True,on_delete=models.PROTECT,db_column='пул_id')
    owner = models.ForeignKey(User,null=True,on_delete=models.PROTECT,related_name='+',db_column='владелец_ресурса_id')
    approver = models.ForeignKey(User,null=True,on_delete=models.PROTECT,related_name='+',db_column='утверждающий_id')
    executor = models.ForeignKey(User,null=True,on_delete=models.PROTECT,related_name='+',db_column='исполнитель_id')
    over_capacity = models.BooleanField(default=False,db_column='сверх_остатка')
    created_at = models.DateTimeField(auto_now_add=True,db_column='создана_в')
    updated_at = models.DateTimeField(auto_now=True,db_column='обновлена_в')
    class Meta:
        db_table = 'позиции_заявки'
        constraints = [models.UniqueConstraint(fields=['demand','number'],name='uq_demand_item')]

class Revision(models.Model):
    requested_name = models.CharField(max_length=255, blank=True)
    item = models.ForeignKey(DemandItem,on_delete=models.PROTECT,related_name='revisions',db_column='позиция_id')
    number = models.PositiveIntegerField(db_column='номер_редакции')
    justification = models.TextField(db_column='обоснование')
    catalog_item = models.ForeignKey(CatalogItem,null=True,on_delete=models.PROTECT,db_column='позиция_каталога_id')
    quantity = models.PositiveIntegerField(null=True,db_column='количество')
    recipients = models.TextField(blank=True,db_column='получатели')
    quarter = models.PositiveSmallIntegerField(null=True,db_column='квартал')
    operation = models.CharField(max_length=32,blank=True,db_column='тип_операции')
    vcpu = models.PositiveIntegerField(null=True)
    ram = models.PositiveIntegerField(null=True,db_column='ram_гб')
    hdd = models.PositiveIntegerField(null=True,db_column='hdd_гб')
    volume_type = models.CharField(max_length=32,blank=True,db_column='тип_объема')
    start_date = models.DateField(null=True,db_column='дата_начала_проекта')
    end_date = models.DateField(null=True,db_column='дата_окончания_проекта')
    tariff = models.ForeignKey(Tariff,null=True,on_delete=models.PROTECT,db_column='тариф_id')
    estimated_cost = models.DecimalField(max_digits=14,decimal_places=2,null=True,db_column='расчетная_стоимость')
    cost_period = models.CharField(max_length=32,blank=True,db_column='период_стоимости')
    test_estimate = models.BooleanField(default=False,db_column='тестовая_оценка')
    validation_status = models.CharField(max_length=32,default='Не проверено',db_column='статус_проверки')
    validation_details = models.JSONField(default=dict,db_column='детали_проверки')
    deficit_details = models.JSONField(default=dict,db_column='детали_дефицита')
    author = models.ForeignKey(User,on_delete=models.PROTECT,db_column='автор_id')
    created_at = models.DateTimeField(auto_now_add=True,db_column='создана_в')
    class Meta:
        db_table = 'редакции_позиций'
        constraints = [models.UniqueConstraint(fields=['item','number'],name='uq_item_revision'),models.CheckConstraint(condition=models.Q(quantity__isnull=True)|models.Q(quantity__gt=0),name='revision_quantity'),models.CheckConstraint(condition=models.Q(quarter__isnull=True)|models.Q(quarter__range=(1,4)),name='revision_quarter'),models.CheckConstraint(condition=models.Q(start_date__isnull=True)|models.Q(end_date__isnull=True)|models.Q(end_date__gte=models.F('start_date')),name='revision_dates'),models.CheckConstraint(condition=models.Q(estimated_cost__isnull=True)|models.Q(estimated_cost__gte=0),name='revision_cost')]

class Reservation(models.Model):
    item = models.OneToOneField(DemandItem,on_delete=models.PROTECT,db_column='позиция_id')
    pool = models.ForeignKey(ResourcePool,on_delete=models.PROTECT,db_column='пул_id')
    revision = models.ForeignKey(Revision,on_delete=models.PROTECT,db_column='редакция_id')
    vcpu = models.PositiveIntegerField(default=0)
    ram = models.PositiveIntegerField(default=0,db_column='ram_гб')
    hdd = models.PositiveIntegerField(default=0,db_column='hdd_гб')
    status = models.CharField(max_length=32,choices=[(x,x) for x in ('Зарезервировано','Выделено','Освобождено')],db_column='статус')
    created_at = models.DateTimeField(auto_now_add=True,db_column='создан_в')
    updated_at = models.DateTimeField(auto_now=True,db_column='обновлен_в')
    class Meta: db_table = 'резервы_вм'

class History(models.Model):
    item = models.ForeignKey(DemandItem,on_delete=models.PROTECT,db_column='позиция_id')
    revision = models.ForeignKey(Revision,on_delete=models.PROTECT,db_column='редакция_id')
    user = models.ForeignKey(User,on_delete=models.PROTECT,db_column='пользователь_id')
    role = models.CharField(max_length=32,choices=Role.choices,db_column='роль_пользователя')
    action = models.CharField(max_length=64,db_column='действие')
    from_status = models.CharField(max_length=64,blank=True,db_column='из_статуса')
    to_status = models.CharField(max_length=64,db_column='в_статус')
    comment = models.TextField(blank=True,db_column='комментарий')
    created_at = models.DateTimeField(auto_now_add=True,db_column='создана_в')
    class Meta:
        db_table = 'история_изменений'
        indexes = [models.Index(fields=['item','created_at'],name='idx_history_item_time')]

class Execution(models.Model):
    item = models.OneToOneField(DemandItem,on_delete=models.PROTECT,db_column='позиция_id')
    approved_revision = models.ForeignKey(Revision,on_delete=models.PROTECT,db_column='утвержденная_редакция_id')
    executor = models.ForeignKey(User,on_delete=models.PROTECT,db_column='исполнитель_id')
    actual_quantity = models.PositiveIntegerField(null=True,db_column='факт_количество')
    actual_vcpu = models.PositiveIntegerField(null=True,db_column='факт_vcpu')
    actual_ram = models.PositiveIntegerField(null=True,db_column='факт_ram_гб')
    actual_hdd = models.PositiveIntegerField(null=True,db_column='факт_hdd_гб')
    actual_cost = models.DecimalField(max_digits=14,decimal_places=2,null=True,db_column='факт_стоимость')
    deviation_reason = models.TextField(blank=True,db_column='причина_отклонения')
    comment = models.TextField(blank=True,db_column='комментарий_исполнения')
    executed_at = models.DateTimeField(null=True,db_column='исполнена_в')
    closed_at = models.DateTimeField(null=True,db_column='закрыта_в')
    class Meta: db_table = 'исполнение_позиций'

class NotificationRead(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    event = models.ForeignKey(History, on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user','event'], name='unique_notice_read')]
