class SuspendExecution(Exception):
    def __init__(self, question: str, context: str = None, messages: list = None):
        self.question = question
        self.context = context
        self.messages = messages or []
        super().__init__(question)
