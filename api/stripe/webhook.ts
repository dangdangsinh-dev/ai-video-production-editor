import Stripe from 'stripe';
import { createClient } from '@supabase/supabase-js';
import { buffer } from 'micro';
import type { IncomingMessage } from 'node:http';
import { getCatalogItemById, getCatalogItemByPriceId } from '../../src/config/stripe';
import type { ApiRequest, ApiResponse } from '../types';

const stripeSecretKey = process.env.STRIPE_SECRET_KEY;
const webhookSecret = process.env.STRIPE_WEBHOOK_SECRET;
const stripe = stripeSecretKey
    ? new Stripe(stripeSecretKey, { apiVersion: '2023-10-16' })
    : null;

const supabaseUrl = process.env.SUPABASE_URL || process.env.VITE_SUPABASE_URL;
const supabaseServiceRoleKey = process.env.SUPABASE_SERVICE_ROLE_KEY;
const supabaseAdmin = supabaseUrl && supabaseServiceRoleKey
    ? createClient(supabaseUrl, supabaseServiceRoleKey, { auth: { persistSession: false } })
    : null;

export const config = {
    api: {
        bodyParser: false,
    },
};

const normalizeStatus = (status?: string | null) => {
    if (!status) return 'active';
    if (['trialing', 'active', 'past_due', 'canceled', 'unpaid', 'incomplete', 'incomplete_expired'].includes(status)) {
        return status;
    }
    return 'active';
};

const upsertTeamBilling = async (payload: {
    teamId: string;
    mode?: string | null;
    planId?: string | null;
    status?: string | null;
    byoEntitled?: boolean | null;
    trialActive?: boolean | null;
}) => {
    if (!supabaseAdmin) throw new Error('Supabase billing is not configured.');
    const { teamId, mode, planId, status, byoEntitled, trialActive } = payload;
    const { error } = await supabaseAdmin
        .from('team_billing')
        .upsert({
            team_id: teamId,
            mode: mode ?? 'trial',
            plan_id: planId ?? null,
            status: status ?? 'active',
            byo_entitled: byoEntitled ?? false,
            trial_active: trialActive ?? false,
            updated_at: new Date().toISOString(),
        }, { onConflict: 'team_id' });
    if (error) throw new Error(`Could not update team billing: ${error.message}`);
};

const ensureTeamBillingRow = async (teamId: string) => {
    if (!supabaseAdmin) throw new Error('Supabase billing is not configured.');
    const { error } = await supabaseAdmin
        .from('team_billing')
        .upsert({
            team_id: teamId,
            mode: 'hosted_lite',
            plan_id: 'lite',
            status: 'active',
            byo_entitled: false,
            trial_active: false,
            updated_at: new Date().toISOString(),
        }, { onConflict: 'team_id', ignoreDuplicates: true });
    if (error) throw new Error(`Could not initialize team billing wallet: ${error.message}`);
};

const grantStripeCredits = async (payload: {
    teamId: string;
    deltaCents: number;
    reason: string;
    stripeEventId: string;
}) => {
    if (!supabaseAdmin) throw new Error('Supabase billing is not configured.');
    const { data, error } = await supabaseAdmin.rpc('apply_stripe_credit_grant', {
        p_team_id: payload.teamId,
        p_stripe_event_id: payload.stripeEventId,
        p_delta_cents: payload.deltaCents,
        p_reason: payload.reason,
        p_source: 'stripe',
    });
    if (error) throw new Error(`Could not apply Stripe credit grant: ${error.message}`);
    if (!data?.ok) throw new Error('Stripe credit grant did not complete.');
    return data;
};

const resolveTeamIdByCustomer = async (customerId?: string | null) => {
    if (!supabaseAdmin || !customerId) return null;
    const { data, error } = await supabaseAdmin
        .from('billing_accounts')
        .select('team_id')
        .eq('stripe_customer_id', customerId)
        .maybeSingle();
    if (error) throw new Error(`Could not resolve Stripe customer team: ${error.message}`);
    return data?.team_id || null;
};

const claimEvent = async (event: Stripe.Event): Promise<'claimed' | 'processed' | 'busy'> => {
    if (!supabaseAdmin) throw new Error('Supabase billing is not configured.');
    const { data, error } = await supabaseAdmin.rpc('claim_stripe_webhook_event', {
        p_event_id: event.id,
        p_event_type: event.type,
        p_payload: event as any,
        p_lease_seconds: 300,
    });
    if (error) throw new Error(`Could not claim Stripe event: ${error.message}`);
    if (data === 'claimed' || data === 'processed' || data === 'busy') return data;
    throw new Error('Stripe event claim returned an invalid state.');
};

const completeEvent = async (eventId: string) => {
    if (!supabaseAdmin) throw new Error('Supabase billing is not configured.');
    const { data, error } = await supabaseAdmin.rpc('complete_stripe_webhook_event', { p_event_id: eventId });
    if (error) throw new Error(`Could not complete Stripe event: ${error.message}`);
    if (data !== true) throw new Error('Stripe event was not in a processing state when completing.');
};

const failEvent = async (eventId: string, reason: string) => {
    if (!supabaseAdmin) return;
    const { error } = await supabaseAdmin.rpc('fail_stripe_webhook_event', {
        p_event_id: eventId,
        p_error: reason.slice(0, 2000),
    });
    if (error) console.error('Could not mark Stripe event failed:', error.message);
};

const resolvePriceIdFromSession = async (sessionId: string): Promise<string | null> => {
    if (!stripe) return null;
    const full = await stripe.checkout.sessions.retrieve(sessionId, {
        expand: ['line_items.data.price'],
    });
    const priceId = full.line_items?.data?.[0]?.price?.id;
    return priceId || null;
};

const handleCheckoutSessionCompleted = async (event: Stripe.Event, session: Stripe.Checkout.Session) => {
    if (!stripe || !supabaseAdmin) return;

    const teamId = session.metadata?.teamId;
    const customerId = typeof session.customer === 'string' ? session.customer : null;
    const subscriptionId = typeof session.subscription === 'string' ? session.subscription : null;
    if (!teamId || !customerId) throw new Error('Checkout session is missing team or customer metadata.');

    const priceId = await resolvePriceIdFromSession(session.id);
    const plan = getCatalogItemByPriceId(priceId || '') || getCatalogItemById(session.metadata?.planId);
    if (!plan) throw new Error(`No billing plan matches Stripe price ${priceId || 'unknown'}.`);

    const { error: accountError } = await supabaseAdmin
        .from('billing_accounts')
        .upsert({
            team_id: teamId,
            stripe_customer_id: customerId,
            stripe_subscription_id: subscriptionId,
            status: session.payment_status || 'paid',
            price_id: priceId || null,
            updated_at: new Date().toISOString(),
        }, { onConflict: 'team_id' });
    if (accountError) throw new Error(`Could not update Stripe billing account: ${accountError.message}`);

    if (plan.mode === 'credit_pack') {
        // Delayed payment methods complete the Checkout session before funds settle.
        // Grant credits only on the paid completion event.
        if (session.payment_status !== 'paid') return;
        await ensureTeamBillingRow(teamId);
        await grantStripeCredits({
            teamId,
            deltaCents: plan.includedCreditsCents,
            reason: 'credit_pack_purchase',
            stripeEventId: event.id,
        });
        return;
    }

    if (plan.mode === 'byo') {
        await upsertTeamBilling({
            teamId,
            mode: 'byo',
            planId: 'byo',
            status: 'active',
            byoEntitled: true,
            trialActive: false,
        });
        return;
    }

    await upsertTeamBilling({
        teamId,
        mode: plan.mode,
        planId: plan.id,
        status: 'active',
        trialActive: false,
    });
};

const handleSubscriptionUpdated = async (subscription: Stripe.Subscription) => {
    if (!supabaseAdmin) return;
    const customerId = typeof subscription.customer === 'string' ? subscription.customer : null;
    const teamId = await resolveTeamIdByCustomer(customerId);
    if (!teamId) throw new Error('Stripe subscription has no mapped team billing account.');

    const priceId = subscription.items.data[0]?.price?.id || null;
    const plan = getCatalogItemByPriceId(priceId);
    const status = normalizeStatus(subscription.status);

    const { error: accountError } = await supabaseAdmin
        .from('billing_accounts')
        .upsert({
            team_id: teamId,
            stripe_customer_id: customerId,
            stripe_subscription_id: subscription.id,
            status,
            price_id: priceId,
            current_period_end: subscription.current_period_end
                ? new Date(subscription.current_period_end * 1000).toISOString()
                : null,
            cancel_at_period_end: Boolean(subscription.cancel_at_period_end),
            updated_at: new Date().toISOString(),
        }, { onConflict: 'team_id' });
    if (accountError) throw new Error(`Could not update Stripe subscription account: ${accountError.message}`);

    await upsertTeamBilling({
        teamId,
        mode: plan?.mode || 'hosted_plan',
        planId: plan?.id || null,
        status,
        trialActive: false,
    });
};

const handleInvoicePaid = async (event: Stripe.Event, invoice: Stripe.Invoice) => {
    if (!supabaseAdmin) return;

    const customerId = typeof invoice.customer === 'string' ? invoice.customer : null;
    const teamId = await resolveTeamIdByCustomer(customerId);
    if (!teamId) throw new Error('Paid Stripe invoice has no mapped team billing account.');

    const priceId = invoice.lines.data[0]?.price?.id || null;
    const plan = getCatalogItemByPriceId(priceId || '');
    if (!plan) throw new Error(`No billing plan matches paid invoice price ${priceId || 'unknown'}.`);
    if (plan.mode === 'credit_pack' || plan.mode === 'byo' || plan.includedCreditsCents <= 0) return;

    await upsertTeamBilling({
        teamId,
        mode: plan.mode,
        planId: plan.id,
        status: 'active',
        trialActive: false,
    });
    await grantStripeCredits({
        teamId,
        deltaCents: plan.includedCreditsCents,
        reason: 'subscription_cycle_credits',
        stripeEventId: event.id,
    });
};

export default async function handler(req: ApiRequest, res: ApiResponse) {
    if (req.method !== 'POST') {
        return res.status(405).send('Method Not Allowed');
    }

    if (!stripe || !supabaseAdmin || !webhookSecret) {
        return res.status(500).send('Stripe webhook is not configured.');
    }

    const signature = req.headers['stripe-signature'];
    if (!signature || Array.isArray(signature)) {
        return res.status(400).send('Missing Stripe signature');
    }

    let event: Stripe.Event;
    try {
        const rawBody = await buffer(req as unknown as IncomingMessage);
        event = stripe.webhooks.constructEvent(rawBody, signature, webhookSecret);
    } catch (error: any) {
        console.error('Webhook signature verification failed:', error?.message);
        return res.status(400).send(`Webhook Error: ${error?.message}`);
    }

    let claimedEventId: string | null = null;
    try {
        const claim = await claimEvent(event);
        if (claim === 'processed') {
            return res.status(200).json({ received: true, duplicate: true });
        }
        if (claim === 'busy') {
            return res.status(500).send('Stripe event is already processing; retry later.');
        }
        claimedEventId = event.id;

        switch (event.type) {
            case 'checkout.session.completed':
            case 'checkout.session.async_payment_succeeded':
                await handleCheckoutSessionCompleted(event, event.data.object as Stripe.Checkout.Session);
                break;
            case 'customer.subscription.updated':
            case 'customer.subscription.deleted':
                await handleSubscriptionUpdated(event.data.object as Stripe.Subscription);
                break;
            case 'invoice.paid':
                await handleInvoicePaid(event, event.data.object as Stripe.Invoice);
                break;
            default:
                break;
        }

        await completeEvent(event.id);
        claimedEventId = null;
    } catch (error: any) {
        console.error('Webhook handling failed:', error?.message || error);
        if (claimedEventId) await failEvent(claimedEventId, error?.message || String(error));
        return res.status(500).send('Webhook handler failed');
    }

    return res.status(200).json({ received: true });
}
