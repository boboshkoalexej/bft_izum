from django import forms
from .models import Category, ResourcePool


class CorrectionForm(forms.Form):
    """Widget definitions; the submission service validates the same rules as first filing."""
    def __init__(self, category, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if category == Category.VM:
            self.fields['pool'] = forms.ModelChoiceField(label='Пул ресурсов',queryset=ResourcePool.objects.order_by('pk'))
            self.fields['pool'].label_from_instance = lambda pool: pool.name
            for key, label in [('vcpu','vCPU'),('ram','RAM, ГБ'),('hdd','HDD, ГБ')]:
                self.fields[key] = forms.IntegerField(label=label,min_value=0,max_value=2147483647)
            for key,label in [('start','Начало проекта'),('end','Окончание проекта')]:
                self.fields[key] = forms.DateField(label=label,required=False,widget=forms.DateInput(
                    format='%Y-%m-%d',attrs={'type':'date'}))
            self.fields['tariff'] = forms.ChoiceField(label='Расчёт стоимости',choices=[
                ('auto','По действующему тарифу'),('unknown','Тариф требует сверки')])
        else:
            self.fields['name'] = forms.CharField(label='Наименование',max_length=255)
            self.fields['quantity'] = forms.IntegerField(label='Количество',min_value=1,max_value=2147483647)
            self.fields['recipients'] = forms.CharField(label='Получатели',max_length=255)
            self.fields['quarter'] = forms.ChoiceField(label='Квартал',choices=[(str(i),str(i)) for i in range(1,5)])
            if category == Category.SOFTWARE:
                self.fields['operation'] = forms.ChoiceField(label='Операция',choices=[
                    ('purchase','Закупка'),('renewal','Продление')])
        self.fields['reason'] = forms.CharField(label='Обоснование',max_length=2000,
                                               widget=forms.Textarea(attrs={'rows':3}))
