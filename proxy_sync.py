import argparse
import logging
import os
import random

import httpx
from flask import Flask, jsonify, request
from waitress import serve

#from round_robin import RoundRobin
#from round_robin_with_backoff import RoundRobin
#from least_outstanding_requests import Least_Outstanding_Requests
#from lor_with_backoffs import Least_Outstanding_Requests
import time

BACKOFF_POWER = 2.0

DROP_MULTIPLIER = 5.0
DROP_FLOOR = 0.2
DROP_CEILING = 2.0

class RoundRobin:

    def __init__(self, backend_servers):
        assert backend_servers is not None
        self.backend_servers = backend_servers
        self.server_index = 0

    def choose_server(self):
        self.server_index = (self.server_index + 1) % len(self.backend_servers)
        count = 0
        #while (self.backend_servers[self.server_index]["online"] == False or self.backend_servers[self.server_index]["slow"] == True) and count < len(self.backend_servers):
        while self.backend_servers[self.server_index]["online"] == False and count < len(self.backend_servers):
            self.server_index = (self.server_index + 1) % len(self.backend_servers)
            count += 1
        return self.backend_servers[self.server_index]

class Least_Outstanding_Requests:

    def __init__(self, backend_servers):
        assert backend_servers is not None
        self.backend_servers = backend_servers

    def choose_server(self):
        min_server = None
        for server in self.backend_servers:
            # skip shutdown servers
            if server["online"] == False:
                continue
            if min_server is None or server["outstanding_requests"] < min_server["outstanding_requests"]:
                min_server = server
        # all offline fall back to first server
        if min_server is None:
            return self.backend_servers[0]
        return min_server

app = Flask(__name__)

backend_servers = []
my_round_robin = None
#my_lor = None

http_client = httpx.Client(
    timeout=httpx.Timeout(2.0, connect=1.0, read=2.0),
    limits=httpx.Limits(max_keepalive_connections=64, max_connections=128),
)

def parse_capability_file(path):
    servers = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            host_port = parts[0]
            if len(parts) > 1:
                apis = parts[1].split(",")
            else:
                apis = []
            servers.append({
                "url": f"http://{host_port}",
                "apis": apis,
                "avg_response_time": 0,
                "last_response_time": 0,
                "best_response_time": 0,
                "backoff_factor": 1,
                "slow": False,
                "num_requests": 0,
                "outstanding_requests": 0,
                "concurrent_failures": 0,
                "online": True,
                "karma": 0,
                "last_probe": 0
            })
    return servers

# Setting up logging
def setup_log(level: str):
    lv = {
            "critical": logging.CRITICAL,
            "error": logging.ERROR,
            "info": logging.INFO,
            "debug": logging.DEBUG
    }.get(level, logging.INFO)

    logging.basicConfig(level = lv, format=f"%(asctime)s [Proxy PID:{os.getpid()}] %(levelname)s: %(message)s")
	
 
def calculate_avg_response_time(server, elapsed_time):
    avg = server["avg_response_time"]
    requests = server["num_requests"]
    server["avg_response_time"] = ((avg * requests) + elapsed_time) / (requests + 1)
    server["num_requests"] = requests + 1

def backoff(server):
    if server["last_response_time"] == 0:
        return False

    # baseline = best-ever response from this server
    if server["best_response_time"] == 0 or server["last_response_time"] < server["best_response_time"]:
        server["best_response_time"] = server["last_response_time"]

    # 1 = normal, 0.5 = hit half the time, 0 = full backoff
    server["backoff_factor"] = min(1, (server["best_response_time"] / server["last_response_time"]) ** BACKOFF_POWER)

    # random skip
    return random.random() > server["backoff_factor"]

@app.route('/proxy/<path:subpath>', methods=['GET'])
def proxy_handler(subpath):
    """
    If the client hits /proxy/api1, we forward to the chosen_server/api1.
    If the client hits /proxy/api2, we forward to the chosen_server/api2.
    """
    # clear shutdowns/slowdown tags every 1s
    now = time.time()
    for server in backend_servers:
        if now - server["last_probe"] >= 1:
            server["online"] = True
            server["slow"] = False
            server["last_probe"] = now

    server = my_round_robin.choose_server()
    #server = my_lor.choose_server()
    #print(server)

    # probabilistic skip based on backoff_factor
    retries = 0
    while backoff(server) and retries < len(backend_servers):
        server = my_round_robin.choose_server()
        #server = my_lor.choose_server()
        retries += 1

    server["outstanding_requests"] += 1

    url = f"{server['url']}/{subpath}"  # e.g. subpath = 'api1' => server_url + '/api1'

    # Forward query params as-is
    query_params = request.args.to_dict()

    if server["concurrent_failures"] > 0 and server["best_response_time"] > 0:
        drop_timeout = min(DROP_CEILING, max(DROP_FLOOR, DROP_MULTIPLIER * server["best_response_time"]))
    else:
        drop_timeout = DROP_CEILING

    try:
        response = http_client.get(url, params=query_params, timeout=drop_timeout)
        elapsed_time = response.elapsed.total_seconds()
        #print(f"Response time of this request: {elapsed_time}")

        # backend returned failure
        if not response.is_success:
            server["concurrent_failures"] += 1
            if server["concurrent_failures"] > 2:
                server["online"] = False
                server["concurrent_failures"] = 0
            return jsonify({"error": f"backend status {response.status_code}"}), response.status_code

        # check for slowdown on success
        server["last_response_time"] = elapsed_time
        if server["avg_response_time"] != 0 and server["last_response_time"] > (server["best_response_time"] * 2):
            server["slow"] = True
        else:
            server["slow"] = False
            # only calculate avg with regular requests
            calculate_avg_response_time(server, elapsed_time)

        stats = server["avg_response_time"]
        #print(f"Average response time of server {server['url']}: {stats}")

        body = response.json() # jump to except on fail

        # success is marked 
        server["online"] = True
        server["concurrent_failures"] = 0

        return jsonify(body), response.status_code
    except Exception as e:
        server["concurrent_failures"] += 1
        if server["concurrent_failures"] > 2:
            server["online"] = False
            server["concurrent_failures"] = 0
        return jsonify({"error": str(e)}), 500
    finally:
        server["outstanding_requests"] -= 1

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--capability_file', type=str, required=True, help='File specifying backend server addresses and supported APIs.')
    parser.add_argument("--log_level", type=str, choices=["critical", "error", "info", "debug"], default="info", help="Set log level.")
    args = parser.parse_args()
    setup_log(args.log_level)

    backend_servers = parse_capability_file(args.capability_file)
    my_round_robin = RoundRobin(backend_servers)
    #my_lor = Least_Outstanding_Requests(backend_servers)
    logging.info("Loaded backend servers from capability file")

    logging.info(f"Proxy listening on port {args.port}")
    serve(app, host='127.0.0.1', port=args.port, threads=64)
