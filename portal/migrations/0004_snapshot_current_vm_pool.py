from django.db import migrations


def snapshot_current_pool(apps, schema_editor):
    Item = apps.get_model('portal', 'DemandItem')
    current = Item.objects.using(schema_editor.connection.alias).filter(
        pool__isnull=False, current_revision__isnull=False).select_related('current_revision', 'pool')
    for item in current.iterator(chunk_size=500):
        revision = item.current_revision
        details = revision.validation_details.copy()
        if 'pool_name' not in details:
            details['pool_name'] = item.pool.name
            revision.validation_details = details
            revision.save(using=schema_editor.connection.alias, update_fields=['validation_details'])


class Migration(migrations.Migration):
    dependencies = [('portal', '0003_consumptionprofile')]
    operations = [migrations.RunPython(snapshot_current_pool, migrations.RunPython.noop)]
