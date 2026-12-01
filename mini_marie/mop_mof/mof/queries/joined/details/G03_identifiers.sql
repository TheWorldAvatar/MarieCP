SELECT DISTINCT framework_id,key identifier FROM mofs.identifiers WHERE framework_id IN (SELECT framework_id FROM mofs_qa.names WHERE alias IN ('dut-67'))
