"""Isolated tests for avatar membership, defaults and trusted paths."""
from pathlib import Path
import sqlite3,sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio,desktop

class AvatarTests(unittest.TestCase):
    def setUp(self):
        db=self.db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.row_factory=sqlite3.Row
        studio.dbinit(db)
        desktop.init(db)
        db.executescript("""
            CREATE TABLE external_members(kind TEXT PRIMARY KEY,agent TEXT,name TEXT);
            INSERT INTO external_members VALUES('grok','first','Same'),('grok:2','second','Same'),('dot','third','Same');
            INSERT INTO desktop(slot,fingerprint,machine) VALUES(1,'device-a','PC'),(2,'device-b','PC');
        """)
        studio.save(db,dict(active=True,profile=dict(name='Test'),rev='unchanged'))

    def save(self,key,src,step='home'):
        return studio.handle(self.db,dict(step=step),'avatar',dict(id=key,avatar=src))

    def state(self):
        return studio.avatar_state(self.db)

    def test_member_isolation_and_restore(self):
        for key,photo in zip(('grok:first','grok:second','dot:third'),studio.AVATARS):
            self.save(key,photo,'check')
        self.db.execute("UPDATE external_members SET name='Other' WHERE agent='second'")
        self.save('grok:first','')
        self.assertEqual(self.state()['avatars'],{'grok:second':'/avatar-02.svg','dot:third':'/avatar-03.svg'})
        self.db.execute("UPDATE external_members SET agent='fourth' WHERE agent='second'")
        self.assertNotIn('grok:second',self.state()['avatars'])
        for stale in ('grok:second','dot:first','grok:third','grok:Same','codex:device-b','workbench'):
            with self.assertRaises(studio.Issue):self.save(stale,'/avatar-01.svg')

    def test_existing_install(self):
        self.db.execute('DROP TABLE member_avatars')
        studio.dbinit(self.db)
        self.save('dot:third','/avatar-01.svg')
        studio.dbinit(self.db)
        self.assertEqual(self.state()['avatars']['dot:third'],'/avatar-01.svg')
        self.assertEqual(studio.config(self.db)['profile']['name'],'Test')

    def test_pc_binding(self):
        first=self.state()['avatarIds']['codex']
        self.assertNotIn('device-a',first)
        self.save(first,'/motion-octopus.svg')
        self.db.execute("UPDATE desktop SET machine='new name' WHERE slot=1")
        self.assertIn(first,self.state()['avatars'])
        self.db.execute("UPDATE desktop SET fingerprint='device-c' WHERE slot=1")
        self.assertNotEqual(self.state()['avatarIds']['codex'],first)
        self.assertEqual(self.state()['avatars'],{})
        with self.assertRaises(studio.Issue):self.save(first,'')

    def test_options_and_validation(self):
        self.assertEqual(len(studio.AVATARS),11)
        for source in [*studio.AVATARS,'data:image/webp;base64,YWJj','']:
            self.save('personal',source)
            self.assertEqual(studio.config(self.db)['profile']['avatar'],source)
        for bad in ('/motion-cat.svg','/avatar-09.svg','/avatar-01.svg?x','https://example.invalid/x',
                    'data:image/svg+xml;base64,YWJj','data:image/png;base64,'+'A'*240000,'/../avatar-01.svg'):
            with self.assertRaises(studio.Issue):self.save('work',bad)
            with self.assertRaises(studio.Issue):self.save('grok:first',bad)
        with self.assertRaises(studio.Issue):self.save('personal','','choose')
        self.save('work','/motion-cloud.svg')
        self.assertEqual(studio.config(self.db)['rev'],'unchanged')
        self.assertEqual(studio.config(self.db)['workAvatar'],'/motion-cloud.svg')
        self.assertEqual(studio.config(self.db)['profile']['avatar'],'')
