"""Read-only consistency check for the BFT 2027 questionnaire layout."""
import re
from decimal import Decimal
from zipfile import BadZipFile

from django.core.management.base import BaseCommand, CommandError
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException


def amount(cell):
    if type(cell.value) not in (int, float) or cell.value < 0:
        raise ValueError(f'{cell.parent.title}!{cell.coordinate}: требуется неотрицательное число.')
    return Decimal(str(cell.value))


def headline_rate(cell):
    match = re.search(r'Стоимость(?: защиты одного сервиса)?\s+([\d\s]+)\s*р\.', str(cell.value), re.I)
    if not match:
        raise ValueError(f'{cell.coordinate}: не распознана годовая ставка.')
    return Decimal(''.join(match[1].split()))


def budget_line(sheet, form_rate, header, department, requested, waf, instruction):
    totals = [s.row for s in sheet['A'] if str(s.value).strip().lower() == 'итого']
    if len(totals) != 1:
        raise ValueError(f'{sheet.title}: требуется одна итоговая строка.')
    last = totals[0]
    rows = list(range(2, last))
    actual = sum(amount(sheet[f'B{i}']) for i in rows)
    declared = amount(sheet[f'B{last}'])
    label = 'WAF' if waf else 'Нейрошлюз'
    lines = [f'{label}: {sheet.title}!B2:B{last-1} = {actual}; B{last} = {declared}; '
             f'разница (итог минус строки) = {declared-actual}.']
    rates = {form_rate.coordinate:amount(form_rate), header.coordinate:headline_rate(header),
             f"Инструкция, {instruction.coordinate}":headline_rate(instruction)}
    if waf:
        for i in rows:
            formula = str(sheet[f'C{i}'].value)
            match = re.fullmatch(rf'=\s*B{i}\s*\*\s*(\d+(?:\.\d+)?)\s*',formula,re.I)
            if not match:
                raise ValueError(f'{sheet.title}!C{i}: формулу ставки нужно сверить вручную.')
            rates[f'лист WAF, C{i}'] = Decimal(match[1])
    sources = {}
    for source, rate in rates.items():
        sources.setdefault(rate,source)
    lines.append('Годовые ставки: '+', '.join(f'{v} ₽ ({source})' for v,source in sources.items())+'.')
    if len(sources)>1 or actual!=declared:
        lines.append('Итоговая бюджетная оценка заблокирована до сверки исходных данных.')
    else:
        lines.append('Ставки и сумма количеств согласованы.')
    matches = [i for i in rows if sheet[f'A{i}'].value == department]
    if len(matches) == 1:
        current = amount(sheet[f'B{matches[0]}'])
        lines.append(f'У подразделения сейчас {current}; в форме указано {requested}.')
        if waf:
            lines.append(f'Инструкция требует общий объём: изменение {requested-current:+}. '
                         f'Если введено дополнение, итог был бы {requested+current}. Сверьте смысл ввода.')
        else:
            lines.append(f'По инструкции указан общий объём; изменение {requested-current:+}.')
    else:
        lines.append('Текущий объём подразделения не определён однозначно.')
    return lines


class Command(BaseCommand):
    help = 'Проверяет исходную книгу БФТ 2027 без изменения книги и базы данных.'
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument('xlsx')

    def handle(self, *args, **options):
        try:
            book = load_workbook(options['xlsx'], data_only=False)
            try:
                sheets = {s.title.strip():s for s in book}
                form = sheets['1.Сбор потребностей']
                output = []
                for name, rate, header, qty, waf in [
                    ('4.Текущие публикации ПЦ','B24','A22','A24',True),
                    ('5.Пользователи Нейрошлюз','H18','G16','G18',False)
                ]:
                    output.extend(budget_line(sheets[name],form[rate],form[header],
                                              form['B1'].value,amount(form[qty]),waf,
                                              sheets['ИНСТРУКЦИЯ']['A48' if waf else 'A1']))
            finally:
                book.close()
        except (OSError, BadZipFile, KeyError, ValueError, InvalidFileException) as exc:
            raise CommandError(f'Не удалось проверить шаблон опросника БФТ 2027: {exc}') from exc
        self.stdout.write('\n'.join(output))
