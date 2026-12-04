"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。

专用的评审采用办理路由（``/api/adoption/*``）必须先于通用资源路由
注册：通用路由含有 ``/api/{module}/{entry_id}`` 这类动态路径，
否则 ``/api/adoption/segments`` 等两段路径会被当成
``module=adoption, entry_id=segments`` 而先命中。
"""
from __future__ import annotations

from app.routers import adoption, resource

ROUTERS = [adoption, resource]
