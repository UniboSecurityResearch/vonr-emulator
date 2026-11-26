# LBIMP of the operator: load balancer in front of its service platforms (/opt/lab/py/nf/lbimp.py)
lab_gw "$ROUTER_IMS_IP"
lab_dns
lab_start lbimp lab_supervise python3 -u /opt/lab/py/nf/lbimp.py
