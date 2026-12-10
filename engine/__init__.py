"""
marketing.engine — ENGINE (control plane): the shared run queue + contract
(bridge), queue publisher dispatch (direct vs Buffer), due-run scheduler
worker, hosted HTTP API (server), and niche campaign templates. The web
interface in web/ and the video flow in process/ both feed this queue.
"""
