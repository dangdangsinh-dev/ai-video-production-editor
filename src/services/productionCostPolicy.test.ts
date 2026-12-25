import test from 'node:test';
import assert from 'node:assert/strict';
import { assessProductionCost, euroCents, normalizeCostPreferences } from './productionCostPolicy.ts';

test('defaults to free, even if saved data is malformed', () => {
    assert.deepEqual(normalizeCostPreferences(null), {mode:'free',budget:''});
    assert.deepEqual(normalizeCostPreferences({mode:'invalid',budget:'NaN'}), {mode:'free',budget:''});
    assert.equal(assessProductionCost('free','paid','20','1',1).allowed,false);
    assert.equal(assessProductionCost('free','free','','',1).allowed,true);
});
test('mixed mode permits free handoff and requires a paid quote and budget', () => {
    assert.equal(assessProductionCost('mixed','free','','',8).allowed,true);
    assert.equal(assessProductionCost('mixed','paid','2','',1).allowed,false);
    assert.equal(assessProductionCost('mixed','paid','2','0',1).allowed,false);
    assert.equal(assessProductionCost('paid','free','2','',1).allowed,false);
});
test('integer cents avoid floating point and budget overshoots', () => {
    assert.equal(euroCents('0,20'),20);
    assert.equal(euroCents('0.199'),null);
    assert.equal(euroCents('-1'),null);
    assert.equal(euroCents('1e3'),null);
    assert.equal(assessProductionCost('paid','paid','1.60','0.20',8).allowed,true);
    assert.equal(assessProductionCost('paid','paid','1.59','0.20',8).allowed,false);
    assert.equal(assessProductionCost('paid','paid','2','1',0).allowed,false);
    assert.equal(assessProductionCost('paid','paid','2','1',Infinity).allowed,false);
});
