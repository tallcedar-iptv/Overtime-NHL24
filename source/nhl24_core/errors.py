"""What the engine raises. str(error) is a sentence for the user; error.code is for the program."""


class CoreError(ValueError):
    code = 'core'

    def __init__(self, message, code=None, detail=''):
        super().__init__(message)
        self.detail = detail            # what the system said, for the log
        if code:
            self.code = code


class SlotError(CoreError):
    code = 'unreadable'


class EditError(CoreError):
    code = 'edit'


class SyncError(CoreError):
    code = 'network'


class Cancelled(CoreError):
    code = 'cancelled'


class SaveError(CoreError):
    code = 'write'

    def __init__(self, message, code=None, backup=None, problems=None, detail=''):
        super().__init__(message, code, detail)
        self.backup = backup
        self.problems = problems or []


class GameRunningError(SaveError):
    code = 'game_running'
