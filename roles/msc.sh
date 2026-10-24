# MSC of the operator (/opt/lab/py/nf/msc.py)
lab_gw "$ROUTER_IMS_IP"
lab_dns
lab_start msc lab_supervise python3 -u /opt/lab/py/nf/msc.py
