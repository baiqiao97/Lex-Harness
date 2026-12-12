"""Narrow illustration from the bundled source snapshot, not a current-law opinion."""
import json
import tempfile
from lex_harness.application import Application
from lex_harness.formal import evaluate_graph, check_source

def demo():
    with tempfile.TemporaryDirectory() as folder:
        app=Application(folder);app.load_public_starter()
        source=next(s for s in app.knowledge.list_sources() if s['identifier']=='法释〔2024〕7号')
        p=next(p for p in app.knowledge.source_passages(source['id']) if p['locator']=='第七条')
        cite={k:p[k] for k in ('identifier','version','locator','passage_hash')};cite.update(passage_id=p['id'],quote=p['text'])
        rule={'id':'demo-art7','effect':'再审场景适用当时的法律司法解释','polarity':True,'all':['民事纠纷案件','公司法施行前已终审'],
              'any':['当事人申请再审','法院按审判监督程序决定再审'],'exceptions':[], 'source':cite,
              'encoding_note':'开发者根据本地快照第七条制作的窄范围示例；未经过独立法学专家审核；不推论其他再审条件、实体结论或整个司法解释。'}
        facts={'民事纠纷案件':'true','公司法施行前已终审':'true','当事人申请再审':'unknown','法院按审判监督程序决定再审':'false'}
        return {'source_snapshot':source['version'],'facts_are_hypotheses':True,'rule':rule,'facts':facts,
                'report':evaluate_graph([rule],facts,on_date='2024-07-01',source_check=lambda s,d:check_source(app.knowledge,s,d),sensitivity_limit=8)}
if __name__=='__main__':print(json.dumps(demo(),ensure_ascii=False,indent=2))
