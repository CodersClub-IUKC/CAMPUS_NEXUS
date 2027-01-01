import { Autocomplete, TextField } from '@mui/material';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { saveErrors, useOpenChargesQuery, useRecordPaymentMutation } from '../api';
import { MemberDots, MonthlyMoney } from '../components/charts';
import { Shell } from '../components/Shell';
import { ButtonLink, Empty, EventDates, Section } from '../components/ui';
import { day, due, greeting, number, plainAmount, plural, short } from '../format';
import type { AssociationAdminData, OpenCharge, Session } from '../types';

/** `picked` is the charge chosen from the follow-up list. */
export function PaymentForm({ picked, onPick }: { picked: OpenCharge | null; onPick: (charge: OpenCharge | null) => void }) {
  const [text, setText] = useState('');
  const [term, setTerm] = useState('');
  const [amount, setAmount] = useState('');
  const amountBox = useRef<HTMLInputElement>(null);
  const [save, { data: saved, error, isLoading, reset }] = useRecordPaymentMutation();
  const { data, isFetching } = useOpenChargesQuery(term);
  useEffect(() => {
    const timer = setTimeout(() => setTerm(picked ? '' : text.trim()), 250);
    return () => clearTimeout(timer);
  }, [text, picked]);
  useEffect(() => {
    if (!picked) return;
    setAmount(number(picked.left));
    amountBox.current?.focus();
    amountBox.current?.select();
  }, [picked]);

  const errors = error ? saveErrors(error) : {};
  const value = Number(plainAmount(amount));
  const after = picked ? picked.left - (Number.isFinite(value) ? value : 0) : null;
  const tooMuch = after !== null && after < 0;
  const amountError = tooMuch ? `This charge has UGX ${number(picked!.left)} left to pay.` : errors.amount_paid?.[0];
  const other = Object.entries(errors).filter(([name]) => name !== 'amount_paid').flatMap(([, messages]) => messages);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!picked || isLoading) return;
    const result = await save({ charge: picked.id, amount: plainAmount(amount) });
    if (result.data) { onPick(null); setText(''); setAmount(''); }
  };
  return (
    <form className="payment" id="record-payment" onSubmit={submit}>
      <h2>Record a payment</h2>
      <Autocomplete
        options={data?.results ?? []} loading={isFetching} filterOptions={(options) => options} value={picked}
        noOptionsText={term ? 'No open charge matches' : 'Nobody owes anything'}
        onChange={(_event, charge) => { reset(); onPick(charge); if (!charge) setAmount(''); }}
        inputValue={text} onInputChange={(_event, next) => setText(next)}
        getOptionLabel={(charge) => charge.member} getOptionKey={(charge) => charge.id}
        isOptionEqualToValue={(a, b) => a.id === b.id}
        renderOption={({ key, ...props }, charge) => (
          <li key={key} {...props}><span className="option"><strong>{charge.member}</strong><small>{charge.title}, {charge.registration_number}</small></span><b>{number(charge.left)}</b></li>
        )}
        renderInput={(params) => <TextField {...params} label="Member" placeholder="Name or registration number" helperText={picked ? picked.title : undefined} />}
      />
      <TextField
        label="Cash received, UGX" value={amount} inputRef={amountBox} fullWidth error={Boolean(amountError)} helperText={amountError}
        onChange={(event) => { setAmount(event.target.value); if (error) reset(); }} slotProps={{ htmlInput: { inputMode: 'decimal' } }}
      />
      <p className="balance"><span>Balance after this payment</span><strong>{after === null ? '–' : `UGX ${number(Math.max(after, 0))}`}</strong></p>
      <button type="submit" className="button solid" disabled={!picked || isLoading || tooMuch || !(value > 0)}>{isLoading ? 'Saving' : 'Save payment'}</button>
      {other.map((message) => <p key={message} className="form-error" role="alert">{message}</p>)}
      {saved && !picked && (
        <p className="form-done" role="status">
          UGX {number(saved.amount)} from {saved.member} is saved as {saved.reference}. {saved.balance > 0 ? `UGX ${number(saved.balance)} is left.` : 'Paid in full.'}
        </p>
      )}
    </form>
  );
}

export function AssociationAdmin({ session, data }: { session: Session; data: AssociationAdminData }) {
  const [picked, setPicked] = useState<OpenCharge | null>(null);
  const { money, billed_members: billed } = data;
  const { links, can_add: canAdd } = session;
  const total = billed.paid + billed.part + billed.unpaid;
  const owing = billed.part + billed.unpaid;
  const pick = (charge: OpenCharge) => {
    setPicked({ ...charge });
    document.getElementById('record-payment')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  };
  const hero = (
    <div className="split even">
      <div className="lead tight">
        <div>
          <p className="hello">{greeting()}, {session.user.first_name}</p>
          {money
            ? (
              <h1 className="money-title">
                UGX {short(money.collected)} in.
                {money.owed > 0 && <span>{short(money.owed)} to go.</span>}
                {total > 0 && money.owed === 0 && <span>All paid up.</span>}
              </h1>
            )
            : <h1 className="money-title">{plural(data.members, 'active member')}.</h1>}
          <p>{total === 0 ? 'Nobody has been billed yet.' : owing === 0 ? `All ${number(total)} billed members have paid.` : `${number(owing)} of ${plural(total, 'billed member')} still ${owing === 1 ? 'owes' : 'owe'} something.`}</p>
        </div>
        <div className="buttons">
          {canAdd.Membership && links['campus_nexus.Membership'] && <ButtonLink href={`${links['campus_nexus.Membership']}new`} icon="user-plus" kind="bright">Add membership</ButtonLink>}
          {canAdd.Expense && links['campus_nexus.Expense'] && <ButtonLink href={`${links['campus_nexus.Expense']}new`} icon="receipt" kind="line">Record expense</ButtonLink>}
        </div>
      </div>
      <div className="dots-side">
        {total === 0
          ? <p className="quiet-line">Each billed member becomes a dot here, filled in once they have paid. {plural(data.members, 'active member')} so far.</p>
          : (
            <>
              <MemberDots {...billed} />
              <dl className="counts">
                <div className="bright"><dt>paid in full</dt><dd>{number(billed.paid)}</dd></div>
                <div><dt>part paid</dt><dd>{number(billed.part)}</dd></div>
                <div><dt>not paid yet</dt><dd>{number(billed.unpaid)}</dd></div>
              </dl>
            </>
          )}
      </div>
    </div>
  );
  return (
    <Shell session={session} hero={hero}>
      <div className="columns wide-right">
        {canAdd.Payment && <PaymentForm picked={picked} onPick={setPicked} />}
        {links['campus_nexus.Charge'] && <Section
          title="Who to follow up" more={`All ${number(data.open_charge_count)}`} href={links['campus_nexus.Charge']}
          note={data.overdue_count > 0 ? `${plural(data.overdue_count, 'charge is', 'charges are')} overdue.` : undefined}
        >
          {data.open_charges.length === 0
            ? <Empty>Nobody owes anything right now.</Empty>
            : (
              <div className="scroll">
                <table className="follow-up">
                  <thead><tr><th>Member</th><th className="for">For</th><th className="due">Due</th><th className="num">Owes (UGX)</th><th><span className="hidden">Action</span></th></tr></thead>
                  <tbody>
                    {data.open_charges.map((charge) => {
                      const when = due(charge.due_date);
                      return (
                        <tr key={charge.id}>
                          <th scope="row">{charge.member}<small className={when.late ? 'due-inline late' : 'due-inline'}>{when.text}</small></th><td className="for">{charge.title}</td>
                          <td className={when.late ? 'due late' : 'due'}>{when.text}</td><td className="num">{number(charge.left)}</td>
                          <td className="num"><button type="button" className="record" aria-label={`Record a payment from ${charge.member}`} onClick={() => pick(charge)}>Record</button></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
        </Section>}
      </div>
      <div className="columns three">
        {money && <Section
          title={money.in_hand >= 0 ? `UGX ${short(money.in_hand)} in hand` : `UGX ${short(-money.in_hand)} overspent`}
          note={<>Last six months, UGX. <strong className="in-word">Money in</strong> above, <strong>money out</strong> below.</>}
        >
          <MonthlyMoney months={data.months} />
        </Section>}
        {links['campus_nexus.Payment'] && <Section title="Latest payments" more="View all" href={links['campus_nexus.Payment']}>
          {data.payments.length === 0 && <Empty>Payments you record show up here.</Empty>}
          <ul className="rows receipts">
            {data.payments.map((payment) => (
              <li key={payment.id}><div><strong>{payment.member}</strong><small>{day(payment.at)}, {payment.method.toLowerCase()}</small></div><b>{number(payment.amount)}</b></li>
            ))}
          </ul>
        </Section>}
        {links['campus_nexus.Event'] && <Section title="Coming up" more="All events" href={links['campus_nexus.Event']}>
          {data.events.length
            ? <EventDates events={data.events} showAssociation={false} />
            : <Empty href={canAdd.Event && links['campus_nexus.Event'] ? `${links['campus_nexus.Event']}new` : undefined} action="Add an event">No events planned yet.</Empty>}
        </Section>}
      </div>
    </Shell>
  );
}
