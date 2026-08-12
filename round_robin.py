class RoundRobin:

    def __init__(self, backend_servers):
        assert backend_servers is not None
        self.backend_servers = backend_servers
        self.server_index = 0

    def choose_server(self):
        self.server_index = (self.server_index + 1) % len(self.backend_servers)
        return self.backend_servers[self.server_index]
