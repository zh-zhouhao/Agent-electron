"""应用层业务异常，由接口层映射为稳定 HTTP 状态码。"""


class ApplicationError(RuntimeError):
    """所有可预期业务错误的基类。"""


class InvalidOperationError(ApplicationError):
    """输入或当前状态不满足业务规则。"""


class NotFoundError(ApplicationError):
    """请求的领域资源不存在。"""


class ConflictError(ApplicationError):
    """资源状态冲突，例如过期会话或重复写入。"""


class SearchUnavailableError(ApplicationError):
    """检索依赖不可用，无法完成本次查询。"""
