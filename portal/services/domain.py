"""Pure business helpers shared by submission and workflow services."""
from decimal import Decimal, ROUND_HALF_UP


def monthly_cost(volumes, rates):
    if len(volumes) != 3 or len(rates) != 3 or any(v is None or v < 0 for v in volumes):
        raise ValueError('Нужны три неотрицательных объёма и три ставки')
    rates = [Decimal(str(r)) for r in rates]
    if any(r < 0 for r in rates):
        raise ValueError('Отрицательная ставка')
    return sum((Decimal(v) * r for v, r in zip(volumes, rates)), Decimal(0)).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP)


def shortage(requested, total, used, reserved):
    """Return per-resource deficit, or None if a requested resource is unverified.

    An unknown capacity does not block a resource dimension that was not requested.
    """
    if any(len(values) != 3 for values in (requested, total, used, reserved)):
        raise ValueError('Для расчёта нужны три ресурса: vCPU, RAM и HDD')
    result = []
    for quantity, capacity, consumed, held in zip(requested, total, used, reserved):
        if quantity is None or quantity < 0:
            raise ValueError('Запрошенный объём должен быть неотрицательным')
        if capacity is None or consumed is None or held is None:
            result.append(None if quantity else 0)
        else:
            result.append(max(0, quantity - (capacity - consumed - held)))
    return None if any(value is None for value in result) else tuple(result)


def aggregate_status(statuses):
    statuses = tuple(statuses)
    if not statuses or all(s == 'Черновик' for s in statuses):
        return 'Черновик'
    if all(s == 'Отклонена' for s in statuses):
        return 'Отклонена'
    if all(s in ('Закрыта', 'Отклонена') for s in statuses):
        return 'Завершена'
    return 'В обработке'
