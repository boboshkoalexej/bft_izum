"""Pure functions for the future workflow; not yet wired to write endpoints."""
from decimal import Decimal, ROUND_HALF_UP


def monthly_cost(volumes, rates):
    if any(v < 0 for v in volumes) or len(volumes) != 3 or len(rates) != 3:
        raise ValueError('Нужны три неотрицательных объёма и три ставки')
    rates = [Decimal(str(r)) for r in rates]
    if any(r < 0 for r in rates):
        raise ValueError('Отрицательная ставка')
    return sum((Decimal(v) * r for v, r in zip(volumes, rates)), Decimal(0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def shortage(requested, total, used, reserved):
    if any(x is None for x in (*total, *used, *reserved)):
        return None
    return tuple(max(0, q - (t-u-r)) for q,t,u,r in zip(requested,total,used,reserved))


def aggregate_status(statuses):
    statuses = tuple(statuses)
    if not statuses or all(s == 'Черновик' for s in statuses):
        return 'Черновик'
    if all(s == 'Отклонена' for s in statuses):
        return 'Отклонена'
    if all(s in ('Закрыта', 'Отклонена') for s in statuses):
        return 'Завершена'
    return 'В обработке'
