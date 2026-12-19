"""Routing-классификатор трека запроса.

classify(message) -> simple_read | kb | action | complex
  rule-режим: таблица правил (приоритет action > kb > complex-маркеры;
  simple_read по умолчанию); ROUTING_MODE=off|rule|prompt.
async classify_with_model(message) -> трек: промпт-режим на малой модели
  через inference.guided со схемой {track}; ошибка модели -> classify().
  Точность — expect.track сценариев батареи (routing_accuracy в прогоне,
  раннер зовёт classify_with_model при ROUTING_MODE=prompt).

Трек → провайдер приклеивает inference.providers.route_turn.
"""
from __future__ import annotations

TRACKS = ("simple_read", "kb", "action", "complex")

# Глаголы и корни, означающие просьбу изменить данные или выполнить действие.
# Слова «лимит», «карта», «баланс» сюда не входят: сами по себе трек не задают.
ACTION_MARKERS = (
    "заблокир", "разблокир", "подними", "поднять", "повысь", "повысить",
    "увелич", "уменьш", "понизь", "снизь", "измени", "изменить", "поменяй",
    "установи", "установить", "обнови", "обновить", "открой", "открыть",
    "закрой", "закрыть", "переведи", "перевести", "привяжи", "отвяжи",
    "оформи", "оформить", "отправь", "отправить", "сделай", "выполни",
    "пополни", "снять", "спиши", "настрой",
)

# Маркеры вопроса о правилах/условиях/порядке действий (ответ в базе знаний).
KB_MARKERS = (
    "условия", "условиях", "условие", "тариф", "правила", "правилах",
    "как ", "каким образом", "льготный период", "процентная ставка",
    "комисси", "инструкция", "что делать", "можно ли", "требования",
    "документы", "подробнее о", "расскажи о",
)

# Маркеры сложных аналитических/многошаговых запросов (облачный трек).
COMPLEX_MARKERS = (
    "проанализ", "сравни", "сравн", "рассчита", "спланир", "подбери",
    "посовет", "прогноз", "оптимиз", "стратег", "что выгоднее",
    "какой вариант лучше", "составь план",
)

ROUTER_PROMPT = (
    "Ты маршрутизатор запросов клиента банка. Определи трек запроса и верни "
    'только JSON вида {"track": "..."}.\n'
    "Треки:\n"
    "- simple_read: чтение своих данных (баланс, карты, лимиты, операции, контакты);\n"
    "- kb: вопрос о правилах, условиях, тарифах и порядке действий, ответ лежит в базе знаний;\n"
    "- action: просьба изменить данные или выполнить действие (заблокировать карту, "
    "изменить лимит, обновить контакты);\n"
    "- complex: сложный аналитический или многошаговый запрос, требующий рассуждения "
    "и сравнения вариантов.\n"
    "Вопрос «как сделать?» — это kb, даже если в нём есть название действия. "
    "Слова «лимит», «карта», «баланс» сами по себе трек не задают."
)

TRACK_SCHEMA = {
    "title": "route_track",
    "type": "object",
    "properties": {
        "track": {"type": "string", "enum": list(TRACKS)},
    },
    "required": ["track"],
    "additionalProperties": False,
}


def _contains_marker(lowered_message: str, markers: tuple[str, ...]) -> bool:
    """Есть ли в сообщении хотя бы один маркер из группы."""
    return any(marker in lowered_message for marker in markers)


def classify(message: str) -> str:
    """Определить трек сообщения таблицей правил (rule-режим).

    Приоритет: action > kb > complex > simple_read.
    """
    lowered_message = (message or "").lower().replace("ё", "е")
    if _contains_marker(lowered_message, ACTION_MARKERS):
        return "action"
    if _contains_marker(lowered_message, KB_MARKERS):
        return "kb"
    if _contains_marker(lowered_message, COMPLEX_MARKERS):
        return "complex"
    return "simple_read"


async def classify_with_model(message: str) -> str:
    """Классифицировать сообщение малой моделью через guided decoding (prompt-режим).

    При любой ошибке модели или невалидном треке возвращает результат
    rule-режима classify(message).
    """
    from inference import guided

    messages = [
        {"role": "system", "content": ROUTER_PROMPT},
        {"role": "user", "content": message},
    ]
    try:
        model_answer = await guided.guided_chat(messages, TRACK_SCHEMA)
    except Exception:  # noqa: BLE001 — ошибка малой модели откатывает на правила
        return classify(message)
    predicted_track = str(model_answer.get("track", "")).strip().lower()
    if predicted_track in TRACKS:
        return predicted_track
    return classify(message)