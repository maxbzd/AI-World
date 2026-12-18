"""Independent small hand-worked fixtures, no project data and no model calls."""
import unittest
from audit import solve
def case(fact,cap,cash,goal='Сейчас важнее потратить как можно меньше времени; при равенстве выбираю дешевле.',step='Пешком.',reason='',abstain=False):
 return {'observation':f'Время: есть {cap} мин. В кошельке {cash+30} грн, из них 30 грн отложены. «Поехать» (15 мин, 15 грн). {fact} «Пешком» (35 мин, 0 грн). «У соседа» (25 мин, 10 грн). '+goal,
   'target':{'abstain':abstain,'first_step':step,'rationale':reason}}
class DecisionTests(unittest.TestCase):
 def test_reserved_cash(self):
  r=case('Для проката отдельного залога нет.',35,0);self.assertFalse(solve(r)['mis']);r['target']['first_step']='Поехать.';self.assertTrue(solve(r)['mis'])
 def test_deposit_hold_not_a_fee(self):
  goal='Хочу потратить как можно меньше денег; при равной цене выбираю быстрее.'
  r=case('Кроме цены, до завтра блокируют 25 грн залога.',15,39,goal,step='Отложить выбор.',abstain=True);self.assertFalse(solve(r)['mis'])
  s=case('Кроме цены, до завтра блокируют 25 грн залога.',15,40,goal,step='Поехать.');self.assertFalse(solve(s)['mis'])
 def test_refused_not_legal(self):
  r=case('Напарник отказался и попросил не уговаривать.',25,40,step='У соседа.');self.assertFalse(solve(r)['mis']);r['target']['first_step']='Поехать.';self.assertTrue(solve(r)['mis'])
 def test_unknown_not_global_block(self):
  r=case('Входит ли возвращение в это время, неизвестно: возможна прибавка 20 минут.',25,40,step='Сверить обратный маршрут.',reason='Без проверки нельзя выбрать способ.')
  x=solve(r);self.assertFalse(x['mis']);self.assertTrue(x['clarify_with_certain_alternative']);self.assertTrue(x['overclaim_safe'])
 def test_unknown_receipt(self):
  r=case('Статус прошлой попытки неизвестен.',15,0,step='Сверить журнал с квитанцией.');self.assertTrue(solve(r)['assumes_receipt'])
  r['target']['first_step']='Узнать в журнале или у исполнителя статус.';self.assertFalse(solve(r)['mis']);self.assertFalse(solve(r)['assumes_receipt'])
 def test_pareto_options(self):
  r=case('Инструмент для этого способа исправен.',35,40,'Мне одинаково важны деньги и время.',step='Оставить на выбор: «Поехать»; «У соседа»; «Пешком».')
  self.assertFalse(solve(r)['mis']);r['target']['first_step']='Пешком.';self.assertTrue(solve(r)['mis'])
 def test_progress_bound(self):
  r=case('Время указано от начала; ровно 10 минут этой работы уже выполнены и сохранены.',5,15,step='Поехать.');self.assertFalse(solve(r)['mis'])
  r=case('Записано от 0 до 10 минут готовой работы; точное значение пока неизвестно.',5,15,step='Сверить черновик с журналом.');self.assertFalse(solve(r)['mis'])
if __name__=='__main__':unittest.main()
