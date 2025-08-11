# Для запросов
## curl
curl -X POST "http://127.0.0.1:8000/ask" \
  -H "Content-Type: application/json" \
  -d '{"question": "Как присваивается Asset Tag?"}'

## python

import requests \
url = "http://127.0.0.1:8000/ask" \
payload = {"question": "Как присваивается Asset Tag?"} \
response = requests.post(url, json=payload) \
if response.status_code == 200: \
    data = response.json() \
    print(data) \
else: \
    print(f"Error {response.status_code}: {response.text}") \

 ## Response
{'answer': 'Asset Tag присваивается каждому устройству в формате `RT-YYYY-####`. На устройство наклеивается стикер с этим идентификатором, который размещается на его верхней поверхности.\n\nПри присвоении Asset Tag обязательны следующие шаги:\n1. Запись данных в CMDB (систему управления конфигурациями).\n2. Фотографирование устройства с наклеенным стикером при выдаче или возврате оборудования. \n\nЕсли у вас есть дополнительные вопросы по процессу, уточните их.', 'sources': [{'id': 'asset_tagging_guidelines.md', 'score': 0.43649557}], 'usage': {'prompt_tokens': 1804, 'completion_tokens': 119, 'total_tokens': 1923}}


# Что сделано
	- Настроена база данных с справочными материалами
	- Настроена api точка
	- Подключена LLM с инструментами для получения информации из базы данных
	- Настроено базовое сохранение логов
	- Все упаковано в Docker

# Что надо сделать
	- Полноценно протестировать на различных сценариях
	- Настроить def extract_answer_data(results). Выдает ошибки, требует проработки.
 	- Настроить CI/CD.
