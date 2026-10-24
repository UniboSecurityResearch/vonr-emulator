# MySQL of the IMS core: PyHSS and the CSCFs (fresh databases at every start)
lab_nf mysql
lab_gw "$ROUTER_IMS_IP"
lab_start mysql bash /mnt/mysql/mysql_init.sh
