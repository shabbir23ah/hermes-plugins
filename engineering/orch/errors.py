class OrchError(Exception):
    code = 1


class ValidationError(OrchError):
    code = 1


class OwnerOnlyError(OrchError):
    code = 3


class NotFoundError(OrchError):
    code = 4


class PreconditionError(OrchError):
    code = 5
