from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models

# 백엔드 파드마다 기동할 때 migrate가 돌아서, 같은 CONCURRENTLY 인덱스를 두 파드가 동시에
# 만들면 서로 기다리다 교착이 난다. 먼저 만들던 쪽이 중단되면 INVALID 인덱스가 남고
# 마이그레이션도 기록되지 않는다. 잠금을 먼저 잡은 파드만 진행하고 나머지는 바로 실패시킨다.
# 기다리게 하면 기다리는 트랜잭션 때문에 CONCURRENTLY가 다시 교착에 걸린다.
# 잠금은 migrate 프로세스의 DB 연결이 끝날 때 풀린다.
# shortcut: 인덱스를 만드는 도중 파드가 죽어 INVALID 인덱스가 남으면 자동으로 정리하지 않는다.
#           그때는 DROP INDEX CONCURRENTLY 후 migrate를 다시 실행한다.
LOCK_KEY = 20261221


def take_lock(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_KEY])
        if not cursor.fetchone()[0]:
            raise RuntimeError("submission 0006: 다른 프로세스가 인덱스를 만들고 있어 건너뜁니다")


class Migration(migrations.Migration):
    # CONCURRENTLY는 트랜잭션 안에서 실행할 수 없고, 만드는 동안 제출 저장을 막지 않는다
    atomic = False

    dependencies = [
        ('submission', '0005_submission_user_accepted_idx'),
    ]

    operations = [
        migrations.RunPython(take_lock, migrations.RunPython.noop),
        AddIndexConcurrently(
            model_name='submission',
            index=models.Index(fields=['create_time'], name='submission_create_time_idx'),
        ),
        AddIndexConcurrently(
            model_name='submission',
            index=models.Index(fields=['contest', 'create_time'], name='submission_contest_time_idx'),
        ),
    ]
