# service platforms of the operator behind its LBIMP: three instances answering the service numbers
# (/opt/lab/py/nf/svcp.py)
lab_gw "$ROUTER_IMS_IP"
lab_dns
lab_start svcp lab_supervise python3 -u /opt/lab/py/nf/svcp.py
