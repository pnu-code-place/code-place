from rest_framework import serializers


class UsernameSerializer(serializers.Serializer):
    # 대회, 문제, 공지 작성자로 비로그인 응답에도 나가므로 메일, 학번 같은 개인정보는 넣지 않는다
    id = serializers.IntegerField()
    username = serializers.CharField()
    avatar = serializers.SerializerMethodField()

    def get_avatar(self, obj):
        return obj.userprofile.avatar
