"""AZILE-App の対話エンジン。

入力の理解は LLM（understanding.py）、返答はシナリオに用意した文から選ぶ（responder.py）。
カテゴリ・状態の変化・評価のルールは config/*.yaml、相談者は scenarios/*.yaml で決める。
"""
