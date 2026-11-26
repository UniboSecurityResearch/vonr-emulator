# SLEVOOSP of the operator: interconnection with the other service providers, with the authorisation and the
# settlement of the calls by OSP through the clearinghouse (/opt/lab/py/nf/slevoosp.py)
lab_gw "$ROUTER_IMS_IP"
lab_dns
lab_start slevoosp lab_supervise python3 -u /opt/lab/py/nf/slevoosp.py
