# ATCF of the operator (/opt/lab/py/nf/atcf.py)
lab_gw "$ROUTER_IMS_IP"
lab_dns
lab_start atcf lab_supervise python3 -u /opt/lab/py/nf/atcf.py
