"""AI Gateway 错误类型（避免 adapters ↔ gateway 循环导入）。"""


class AIGatewayError(Exception):
    def __init__(self, message, provider_type=None, attempts=None):
        super().__init__(message)
        self.provider_type = provider_type
        self.attempts = attempts or []
