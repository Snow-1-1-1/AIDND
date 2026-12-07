"""Bind adventure callbacks without importing the storyteller during engine initialization."""
class TableHost:
    def ask(self,*args,**kwargs):
        from dm import deepseek
        return deepseek.ask(*args,**kwargs)

    def invalid_reply(self,message):
        from dm.deepseek import ModelError
        return ModelError(message)

    def remember(self,*args,**kwargs):
        from dm.narration import remember
        return remember(*args,**kwargs)

    def current_check(self,text):
        from dm.check_request import intent
        return intent(text)=="current"

    def spell_references(self,name):
        from dm.handbook_service import spell_references
        return spell_references(name)

    def observer(self,text,party):
        from dm.party_witnesses import observer
        return observer(text,party)
