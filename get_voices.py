# -*- coding: utf-8 -*-
import requests
import json

try:
    response = requests.get('https://tts.fahu.workers.dev/voices')
    voices = response.json()

    # 筛选中文语音
    zh_voices = [v for v in voices if v.get('Locale', '').startswith('zh-')]

    print("中文语音总数: {}".format(len(zh_voices)))
    print("=" * 80)

    for v in zh_voices:
        short_name = v.get('ShortName', '')
        local_name = v.get('LocalName', v.get('DisplayName', ''))
        gender = '女' if v.get('Gender') == 'Female' else '男'
        locale = v.get('Locale', '')

        print("{}".format(short_name))
        print("  名称: {} ({})".format(local_name, gender))
        print("  地区: {}".format(locale))
        print("")

except Exception as e:
    print("错误: {}".format(e))
