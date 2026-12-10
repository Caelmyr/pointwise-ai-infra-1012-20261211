ROUTES = {
    "/healthz": ("GET", "health"),
    "/routes": ("GET", "routes"),
    "/station": ("GET", "station"),
    "/station/experiments": ("GET", "experiments"),
    "/station/readiness": ("POST", "readiness"),
    "/dispatch/jobs": ("POST", "jobs"),
    "/dispatch/lease": ("POST", "lease"),
    "/experiment/timings": ("POST", "timings"),
    "/experiment/report": ("POST", "report"),
    "/dispatch/deploy": ("POST", "deploy"),
    "/dispatch/claim": ("POST", "claim"),
    "/dispatch/finish": ("POST", "finish"),
    "/dispatch/capacity": ("GET", "capacity"),
}


def describe():
    return [{"method": verb, "path": path} for path, (verb, _) in ROUTES.items()]
