# ATCF of the operator (/shared/py/nf/atcf.py)
lab_gw "$ROUTER_IMS_IP"
lab_dns
lab_start atcf lab_supervise python3 -u /shared/py/nf/atcf.py
