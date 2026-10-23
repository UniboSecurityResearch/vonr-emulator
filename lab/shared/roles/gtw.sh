# GTW of the operator (/shared/py/nf/gtw.py)
lab_gw "$ROUTER_IMS_IP"
lab_dns
lab_start gtw lab_supervise python3 -u /shared/py/nf/gtw.py
