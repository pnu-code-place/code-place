"""로그인한 학생의 접속 기록. 관리자 실시간 현황의 '지금 접속 중'에 쓴다.

분 단위 Redis 집합(`online:<분>`)에 사용자 id를 넣는다. 세션 활동 시각을 갱신할 때
(세션마다 60초에 한 번, SessionRecordMiddleware)만 기록해서 요청마다 Redis에 쓰지 않는다.
키는 65분 뒤 사라지므로 따로 지우지 않는다.
"""
import logging
import time

from utils.cache import cache

logger = logging.getLogger(__name__)

KEY = "online:{}"
TTL_SECONDS = 65 * 60


def minute_of(ts=None):
    return int((time.time() if ts is None else ts) // 60)


def record(user_id, ts=None):
    key = KEY.format(minute_of(ts))
    # 접속 기록이 안 돼도 요청은 막지 않는다
    try:
        pipe = cache.pipeline()
        pipe.sadd(key, user_id)
        pipe.expire(key, TTL_SECONDS)
        pipe.execute()
    except Exception:
        logger.warning("online user record failed", exc_info=True)


def count_users(windows):
    """[(시작 분, 끝 분), ...] 마다 그 사이(양끝 포함)에 기록된 서로 다른 사용자 수"""
    pipe = cache.pipeline()
    for start, end in windows:
        pipe.sunion([KEY.format(m) for m in range(start, end + 1)])
    return [len(members) for members in pipe.execute()]
