SELECT count(DISTINCT m.framework_id) frameworks FROM mofs_qa.frameworks m JOIN mofs_qa.elements e USING(framework_id) WHERE experimental_evidence AND e.element='Zr'
