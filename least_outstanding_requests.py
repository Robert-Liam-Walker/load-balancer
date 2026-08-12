class Least_Outstanding_Requests:

    def __init__(self, backend_servers):
        assert backend_servers is not None
        self.backend_servers = backend_servers
        self.server_index = 0

    def choose_server(self):
        #self.server_index = (self.server_index + 1) % len(self.backend_servers)
        #return self.backend_servers[self.server_index]
        min_outstanding_requests_server = self.backend_servers[0]
        for server in self.backend_servers:
            if server["outstanding_requests"] < min_outstanding_requests_server["outstanding_requests"]:
                min_outstanding_requests_server = server
        return min_outstanding_requests_server
