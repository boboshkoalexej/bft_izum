from django.test import SimpleTestCase
from openpyxl import Workbook

from portal.management.commands.check_survey import budget_line


class SurveyChecks(SimpleTestCase):
    def setUp(self):
        book = Workbook()
        self.sheet = book.active
        self.sheet.append(['Подразделение','Количество','Стоимость'])
        self.sheet.append(['Дирекция',22,'=B2*1000'])
        self.sheet.append(['Отдел',2,'=B3*1000'])
        self.sheet.append(['Итого',24,'=SUM(C2:C3)'])
        self.form = book.create_sheet('Заявка')
        self.form['B24'] = 1000
        self.form['A22'] = 'Стоимость 1000 р. за год'
        self.form['A48'] = 'Стоимость защиты одного сервиса 1000 р. в год'

    def report(self):
        return '\n'.join(budget_line(self.sheet,self.form['B24'],self.form['A22'],
                                     'Дирекция',2,True,self.form['A48']))

    def test_corrected_source_passes(self):
        self.assertIn('разница (итог минус строки) = 0',self.report())
        self.assertIn('согласованы',self.report())
        self.assertNotIn('заблокирована',self.report())

    def test_conflict_only_in_instruction(self):
        self.form['A48'] = 'Стоимость защиты одного сервиса 7500 р. в год'
        self.assertIn('7500 ₽',self.report())
        self.assertIn('заблокирована',self.report())

    def test_unrecognised_formula_and_missing_quantity(self):
        self.sheet['C2'] = '=B2*D2'
        with self.assertRaisesRegex(ValueError,'сверить вручную'):
            self.report()
        self.sheet['C2'] = '=B2*1000'
        self.sheet['B2'] = None
        with self.assertRaisesRegex(ValueError,'B2'):
            self.report()
