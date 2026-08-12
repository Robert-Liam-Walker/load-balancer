import time
import random
class Least_Outstanding_Requests:

    def __init__(self, backend_servers):
        assert backend_servers is not None
        self.backend_servers = backend_servers
        self.server_index = 0
        self.karma_reset_timer = time.time()
        self.karma_update_timer = time.time()

    def choose_server(self):
        
        # round robin 50% of the time ?
        #if random.random() < 0.5:
        #    self.server_index = (self.server_index + 1) % len(self.backend_servers)
        #    return self.backend_servers[self.server_index]
            
        # otherwise karma-based priority
        # every five seconds, reset karma (and round-robin) (helps route to slow/shutdown to update them)
        if time.time() - self.karma_reset_timer >= 5:
            self.server_index = (self.server_index + 1) % len(self.backend_servers)
            self.karma_reset_timer = time.time()
            for server in self.backend_servers:
                server["karma"] = 0
            return self.backend_servers[self.server_index]
    
        # check lor server
        min_outstanding_requests_server = self.backend_servers[0]
        for server in self.backend_servers:
            if server["outstanding_requests"] < min_outstanding_requests_server["outstanding_requests"]:
                min_outstanding_requests_server = server
                
        # check fastest responding server
        fastest_server = self.backend_servers[0]
        for server in self.backend_servers:
            if server["avg_response_time"] < fastest_server["avg_response_time"]:
                fastest_server = server
        
        # update karma at most once per second
        #if time.time() - self.karma_update_timer >= 1:
        for server in self.backend_servers:
            if server["slow"]:
                server["karma"] -= 10
            # what to do on shutdown?
            if server["online"] == False:
                server["karma"] -= 20
            if server["url"] == min_outstanding_requests_server["url"]:
                server["karma"] += 5
            if server["url"] == fastest_server["url"]:
                server["karma"] += 2
        #    self.karma_update_timer = time.time()
        
        # choose highest karma
        max_karma_server = self.backend_servers[0]
        for server in self.backend_servers:
            if server["karma"] > max_karma_server["karma"]:
                max_karma_server = server
                
        # decay all karma
        #for server in self.backend_servers:
        #    server["karma"] -= 1
        # no decay for now

        return max_karma_server
