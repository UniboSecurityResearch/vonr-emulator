# MongoDB of the operator: the 5G subscribers (UDR, PCF, BSF), provisioned at every start
lab_nf mongo
lab_gw "$ROUTER_SBI_IP"
mkdir -p /data/db /data/configdb
chown -R mongodb /data/db /data/configdb
lab_start mongod gosu mongodb mongod --bind_ip_all --dbpath /data/db
lab_start provision bash -c '
	until mongosh --quiet --eval "db.runCommand({ping: 1})" >/dev/null 2>&1; do sleep 2; done
	mongosh --quiet open5gs /mnt/mongo/open5gs-subscribers.js'
