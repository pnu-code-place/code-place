from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class Migration(migrations.Migration):
    # CONCURRENTLY는 트랜잭션 안에서 실행할 수 없고, 만드는 동안 제출 저장을 막지 않는다
    atomic = False

    dependencies = [
        ('submission', '0005_submission_user_accepted_idx'),
    ]

    operations = [
        AddIndexConcurrently(
            model_name='submission',
            index=models.Index(fields=['create_time'], name='submission_create_time_idx'),
        ),
        AddIndexConcurrently(
            model_name='submission',
            index=models.Index(fields=['contest', 'create_time'], name='submission_contest_time_idx'),
        ),
    ]
