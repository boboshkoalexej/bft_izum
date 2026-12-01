"""Role-scoped querysets: every page and action starts from this boundary."""
from portal.models import DemandItem, Role


def visible_items(user):
    qs = DemandItem.objects.select_related(
        'demand', 'current_revision', 'approved_revision', 'owner', 'approver', 'executor', 'pool'
    )
    if not getattr(user, 'is_authenticated', False):
        return qs.none()
    if user.role == Role.INITIATOR:
        return qs.filter(demand__initiator=user)
    field = {
        Role.OWNER: 'owner',
        Role.APPROVER: 'approver',
        Role.EXECUTOR: 'executor',
    }.get(user.role)
    return qs.filter(**{field: user}) if field else qs.none()
