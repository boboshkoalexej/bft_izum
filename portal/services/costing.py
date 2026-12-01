"""Criterion 5: Decimal-based catalog estimates and structured server previews."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MAX_COST = Decimal('999999999999.99')
PERIODS = ('разово', 'месяц', 'год')
RESOURCES = ('vcpu', 'ram', 'hdd')


def catalog_estimate(catalog, quantity):
    """Return (revision fields, warning). Unknown prices never become zero."""
    if type(quantity) is not int or quantity < 1:
        return {}, ''  # submission validation reports quantity errors
    if catalog.unit_price is None:
        return {}, 'Цена за единицу в каталоге отсутствует. Стоимость не рассчитана.'
    if catalog.price_period not in PERIODS:
        return {}, 'Период цены в каталоге не определён. Стоимость не рассчитана.'
    try:
        price = Decimal(str(catalog.unit_price))
        if not price.is_finite() or price < 0:
            raise ValueError
        amount = (price * quantity).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return {}, 'Некорректная цена в каталоге. Стоимость не рассчитана.'
    if amount > MAX_COST:
        return {}, 'Оценка превышает диапазон хранения стоимости.'
    return {'estimated_cost': amount, 'cost_period': catalog.price_period,
            'test_estimate': True}, ''  # current catalog has no provenance flag


def mark_shared_warning(values):
    """A shared shortage must not hide an unknown requested capacity."""
    if any(values.get('deficit_details', {}).get(r, 0) is None
           and (values.get(r) or 0) > 0 for r in RESOURCES):
        values['validation_status'] = 'Не проверено'
    else:
        values['validation_status'] = 'Предупреждение'


def has_deficit(values):
    return any((v or 0) > 0 for v in values.get('deficit_details', {}).values()) or any(
        (v or 0) > 0 for v in values.get('validation_details', {}).get('shared_deficit', {}).values())


def preview_estimates(checked):
    """JSON-compatible estimates, with separate totals for incomparable periods."""
    rows, totals = [], {}
    unknown_count = 0
    for number, (category, pool, _, values) in enumerate(checked, 1):
        amount = values.get('estimated_cost')
        period = values.get('cost_period') or ''
        details = values.get('validation_details', {})
        if amount is None or period not in PERIODS:
            unknown_count += 1
        else:
            totals[period] = totals.get(period, Decimal('0')) + amount
        available = None if pool is None else {
            r: None if getattr(pool, 'total_'+r) is None else
            getattr(pool, 'total_'+r) - getattr(pool, 'used_'+r) - getattr(pool, 'reserved_'+r)
            for r in RESOURCES}
        rows.append({'number': number, 'category': str(category),
                     'estimated_cost': None if amount is None else format(amount, '.2f'),
                     'cost_period': period, 'test_estimate': bool(values.get('test_estimate')),
                     'validation_status': values.get('validation_status', 'Не проверено'),
                     'pool': None if pool is None else pool.name,
                     'requested': None if pool is None else {r: values.get(r) for r in RESOURCES},
                     'available': available,
                     'deficit': values.get('deficit_details', {}),
                     'shared_deficit': details.get('shared_deficit', {}),
                     'tariff_version': getattr(values.get('tariff'), 'version', None)})
    return {'estimates': rows, 'totals_by_period': {p: format(totals[p], '.2f') for p in PERIODS if p in totals},
            'unknown_cost_count': unknown_count}
