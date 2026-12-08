module cti_project::table_dof;

use sui::table::{Self, Table};
use sui::object_table::{Self, ObjectTable};
use sui::clock::{Self, Clock};
use sui::event;

// ==========================================
// ERROR CODES
// ==========================================

const E_NOT_MANAGER: u64 = 1;
const E_DUPLICATE_PRODUCER: u64 = 2;
const E_PRODUCER_LIMIT: u64 = 3;
const E_NOT_PRODUCER: u64 = 4;
const E_INVALID_TIER: u64 = 5;
const E_CTI_NOT_FOUND: u64 = 6;

// ==========================================
// DATA STRUCTURES
// ==========================================

// Manager authorization capability
public struct ManagerCap has key {
    id: UID,
    manager: address,
}

// Consumer request record
public struct Request has store {
    consumer: address,
    count: u64,
    timestamps: vector<u64>,
}

// Individual CTI object
public struct CTI has key, store {
    id: UID,
    producer: address,
    content: vector<u8>,
    tier: u8,
    created_at: u64,
    requests: Table<address, Request>,
}


// Central CTI collection - Bag of Dynamic Fields
public struct CTICollection has key {
    id: UID,
    manager: address,
    producers: vector<address>,
    cti_objects: ObjectTable<ID, CTI>,
    reputation: Table<address, u64>,
    ranked_ctis: vector<ID>,
    cti_producers: Table<ID, address>,
}


// Records successful CTI creation
public struct CTICreated has copy, drop {
    cti_id: ID,
    producer: address,
    tier: u8,
    timestamp: u64,
}

// Records successful consumer access
public struct CTIAccessed has copy, drop {
    cti_id: ID,
    consumer: address,
    producer: address,
    count: u64,
    timestamp: u64,
    content: vector<u8>,
}

// ==========================================
// MANAGER INITIALIZATION
// ==========================================

// Runs automatically when the package is published
fun init(ctx: &mut TxContext) {
    let manager = ctx.sender();

    let cap = ManagerCap {
        id: object::new(ctx),
        manager,
    };

    transfer::transfer(cap, manager);
}

// Creates the shared CTI collection
public fun create_cti_collection(
    cap: &ManagerCap,
    ctx: &mut TxContext,
) {
    assert!(
        ctx.sender() == cap.manager,
        E_NOT_MANAGER
    );

 
let collection = CTICollection {
    id: object::new(ctx),
    manager: ctx.sender(),
    producers: vector[],
    cti_objects: object_table::new(ctx),
    reputation: table::new(ctx),
    ranked_ctis: vector[],
    cti_producers: table::new(ctx),
};

    transfer::share_object(collection);
}

// ==========================================
// PRODUCER REGISTRATION
// ==========================================

// Registers an authentic producer
public fun enter_producer(
    collection: &mut CTICollection,
    producer: address,
    ctx: &TxContext,
) {
    assert!(
        ctx.sender() == collection.manager,
        E_NOT_MANAGER
    );

    assert!(
        !vector::contains(&collection.producers, &producer),
        E_DUPLICATE_PRODUCER
    );

    assert!(
        vector::length(&collection.producers) < 3,
        E_PRODUCER_LIMIT
    );

    vector::push_back(
        &mut collection.producers,
        producer
    );

    // Specific 3: initialize producer reputation
    table::add(
        &mut collection.reputation,
        producer,
        0
    );
}

// ==========================================
// CTI CREATION - DIRECT DYNAMIC FIELDS
// ==========================================

public fun create_cti(
    collection: &mut CTICollection,
    content: vector<u8>,
    tier: u8,
    clock: &Clock,
    ctx: &mut TxContext,
) {
    let producer = ctx.sender();

    // Only registered producers can create CTIs
    assert!(
        vector::contains(
            &collection.producers,
            &producer
        ),
        E_NOT_PRODUCER
    );

    // Validate the CTI tier
    assert!(
        tier >= 1 && tier <= 4,
        E_INVALID_TIER
    );

    // Obtain blockchain timestamp
    let timestamp = clock::timestamp_ms(clock);

    // Create a new CTI object
    let cti = CTI {
        id: object::new(ctx),
        producer,
        content,
        tier,
        created_at: timestamp,
        requests: table::new(ctx),
    };

    // Retrieve the CTI object's unique ID
    let cti_id = object::id(&cti);

    // Store directly under the collection
  object_table::add(
    &mut collection.cti_objects,
    cti_id,
    cti
);

    // Register CTI for Specific 3 ranking
    vector::push_back(
        &mut collection.ranked_ctis,
        cti_id
    );

    // Associate the CTI with its producer
    table::add(
        &mut collection.cti_producers,
        cti_id,
        producer
    );

    // Rank newly created CTIs by producer reputation
rank_ctis(collection);

    // Record successful creation
    event::emit(CTICreated {
        cti_id,
        producer,
        tier,
        timestamp,
    });
}


// ==========================================
// CONSUMER ACCESS AND REQUEST TRACKING
// ==========================================

public fun access_cti(
    collection: &mut CTICollection,
    cti_id: ID,
    clock: &Clock,
    ctx: &TxContext,
): vector<u8> {

    // Identify the consumer
    let consumer = ctx.sender();

    // Retrieve the current blockchain timestamp
    let timestamp = clock::timestamp_ms(clock);

    // Verify that the requested CTI exists
    assert!(
        table::contains(
            &collection.cti_producers,
            cti_id
        ),
        E_CTI_NOT_FOUND
    );

    // Retrieve the CTI using Direct Dynamic Fields
    let cti = object_table::borrow_mut<ID, CTI>(
    &mut collection.cti_objects,
    cti_id
);

    let producer = cti.producer;
    let content = cti.content;

    // Check whether this consumer has accessed
    // the CTI before
    if (table::contains(&cti.requests, consumer)) {

        // Retrieve existing request record
        let request = table::borrow_mut(
            &mut cti.requests,
            consumer
        );

        // Increment request frequency
        request.count = request.count + 1;

        // Append current access timestamp
        vector::push_back(
            &mut request.timestamps,
            timestamp
        );

    } else {

        // Create the consumer's first request
        let request = Request {
            consumer,
            count: 1,
            timestamps: vector[timestamp],
        };

        table::add(
            &mut cti.requests,
            consumer,
            request
        );
    };

    // Retrieve updated request information
    let request = table::borrow(
        &cti.requests,
        consumer
    );

   event::emit(CTIAccessed {
    cti_id,
    consumer: request.consumer,
    producer,
    count: request.count,
    timestamp,
    content: copy content,
});

// Specific 3: increase producer reputation
update_reputation(
    collection,
    producer,
    cti_id
);

// Specific 3: automatically rank CTIs
rank_ctis(collection);

// Return the original CTI JSON content
content
}
// Records changes to producer reputation
public struct ReputationUpdated has copy, drop {
    producer: address,
    old_score: u64,
    new_score: u64,
    cti_id: ID,
}

// ==========================================
// SPECIFIC 3 - PRODUCER REPUTATION
// ==========================================

fun update_reputation(
    collection: &mut CTICollection,
    producer: address,
    cti_id: ID,
) {
    let score = table::borrow_mut(
        &mut collection.reputation,
        producer
    );

    let old_score = *score;
    let new_score = old_score + 1;

    // Update on-chain reputation
    *score = new_score;

    // Record the reputation change
    event::emit(ReputationUpdated {
        producer,
        old_score,
        new_score,
        cti_id,
    });
}


// ==========================================
// SPECIFIC 3 - DYNAMIC CTI RANKING
// ==========================================

// Retrieves the reputation associated with a CTI
fun cti_reputation(
    collection: &CTICollection,
    cti_id: ID,
): u64 {
    let producer = *table::borrow(
        &collection.cti_producers,
        cti_id
    );

    *table::borrow(
        &collection.reputation,
        producer
    )
}

// Sorts CTI objects by producer reputation
// Uses insertion sort in descending order
fun rank_ctis(
    collection: &mut CTICollection
) {
    let length = vector::length(
        &collection.ranked_ctis
    );

    let mut i = 1;

    while (i < length) {

        let mut j = i;

        while (j > 0) {

            let current_id = *vector::borrow(
                &collection.ranked_ctis,
                j
            );

            let previous_id = *vector::borrow(
                &collection.ranked_ctis,
                j - 1
            );

            let current_score = cti_reputation(
                collection,
                current_id
            );

            let previous_score = cti_reputation(
                collection,
                previous_id
            );

            // Preserve existing order for equal scores
            if (current_score <= previous_score) {
                break
            };

            // Move higher reputation CTI forward
            vector::swap(
                &mut collection.ranked_ctis,
                j,
                j - 1
            );

            j = j - 1;
        };

        i = i + 1;
    };
}


// ==========================================
// PUBLIC GETTER FUNCTIONS
// ==========================================

// Returns a producer's current reputation
public fun get_reputation(
    collection: &CTICollection,
    producer: address,
): u64 {
    *table::borrow(
        &collection.reputation,
        producer
    )
}

// Returns CTIs in ranked order
public fun get_rankings(
    collection: &CTICollection,
): vector<ID> {
    collection.ranked_ctis
}

// Returns registered producer addresses
public fun get_producers(
    collection: &CTICollection,
): vector<address> {
    collection.producers
}

// Returns the consumer's request count
public fun get_request_count(
    collection: &CTICollection,
    cti_id: ID,
    consumer: address,
): u64 {
    let cti = object_table::borrow<ID, CTI>(
    &collection.cti_objects,
    cti_id
);

    if (table::contains(&cti.requests, consumer)) {
        let request = table::borrow(
            &cti.requests,
            consumer
        );

        request.count
    } else {
        0
    }
}

// Returns the consumer's access timestamps
public fun get_request_timestamps(
    collection: &CTICollection,
    cti_id: ID,
    consumer: address,
): vector<u64> {
let cti = object_table::borrow<ID, CTI>(
    &collection.cti_objects,
    cti_id
);

    if (table::contains(&cti.requests, consumer)) {
        let request = table::borrow(
            &cti.requests,
            consumer
        );

        request.timestamps
    } else {
        vector[]
    }
}


// ==========================================
// UNIT TESTING
// ==========================================

#[test_only]
use sui::test_scenario as ts;

// Test manager initialization and producer registration
#[test]
fun test_producer_registration() {

    let manager = @0xA;
    let producer1 = @0xB;
    let producer2 = @0xC;
    let producer3 = @0xD;

    // Simulate package publication
    let mut scenario = ts::begin(manager);

    init(ts::ctx(&mut scenario));

    // Manager creates the CTI collection
    ts::next_tx(&mut scenario, manager);

    {
        let cap =
            ts::take_from_sender<ManagerCap>(&scenario);

        create_cti_collection(
            &cap,
            ts::ctx(&mut scenario)
        );

        ts::return_to_sender(&scenario, cap);
    };

    // Register three producers
    ts::next_tx(&mut scenario, manager);

    {
        let mut collection =
            ts::take_shared<CTICollection>(&scenario);

        enter_producer(
            &mut collection,
            producer1,
            ts::ctx(&mut scenario)
        );

        enter_producer(
            &mut collection,
            producer2,
            ts::ctx(&mut scenario)
        );

        enter_producer(
            &mut collection,
            producer3,
            ts::ctx(&mut scenario)
        );

        // Verify all three producers are registered
        let producers = get_producers(&collection);

        assert!(vector::length(&producers) == 3, 100);

        // Verify initial reputation scores
        assert!(
            get_reputation(&collection, producer1) == 0,
            101
        );

        assert!(
            get_reputation(&collection, producer2) == 0,
            102
        );

        assert!(
            get_reputation(&collection, producer3) == 0,
            103
        );

        ts::return_shared(collection);
    };

    ts::end(scenario);
}


// Test consumer access, reputation and ranking
#[test]
fun test_reputation_and_ranking() {

    let manager = @0xA;
    let producer1 = @0xB;
    let producer2 = @0xC;
    let consumer = @0xE;

    let mut scenario = ts::begin(manager);

    init(ts::ctx(&mut scenario));

    // Create collection
    ts::next_tx(&mut scenario, manager);

    {
        let cap =
            ts::take_from_sender<ManagerCap>(&scenario);

        create_cti_collection(
            &cap,
            ts::ctx(&mut scenario)
        );

        ts::return_to_sender(&scenario, cap);
    };

    // Register producers
    ts::next_tx(&mut scenario, manager);

    {
        let mut collection =
            ts::take_shared<CTICollection>(&scenario);

        enter_producer(
            &mut collection,
            producer1,
            ts::ctx(&mut scenario)
        );

        enter_producer(
            &mut collection,
            producer2,
            ts::ctx(&mut scenario)
        );

        ts::return_shared(collection);
    };

    // Producer 1 creates CTI 1
    ts::next_tx(&mut scenario, producer1);

    let cti1_id = {
        let mut collection =
            ts::take_shared<CTICollection>(&scenario);

        let clock = clock::create_for_testing(
            ts::ctx(&mut scenario)
        );

        create_cti(
            &mut collection,
            b"CTI 1",
            1,
            &clock,
            ts::ctx(&mut scenario)
        );

        let rankings = get_rankings(&collection);
        let id = *vector::borrow(&rankings, 0);

        clock::destroy_for_testing(clock);

        ts::return_shared(collection);

        id
    };

    // Producer 2 creates CTI 2
    ts::next_tx(&mut scenario, producer2);

    let cti2_id = {
        let mut collection =
            ts::take_shared<CTICollection>(&scenario);

        let clock = clock::create_for_testing(
            ts::ctx(&mut scenario)
        );

        create_cti(
            &mut collection,
            b"CTI 2",
            2,
            &clock,
            ts::ctx(&mut scenario)
        );

        let rankings = get_rankings(&collection);
        let id = *vector::borrow(&rankings, 1);

        clock::destroy_for_testing(clock);

        ts::return_shared(collection);

        id
    };

    // Consumer accesses CTI 1 once
    ts::next_tx(&mut scenario, consumer);

    {
        let mut collection =
            ts::take_shared<CTICollection>(&scenario);

        let clock = clock::create_for_testing(
            ts::ctx(&mut scenario)
        );

        let content = access_cti(
            &mut collection,
            cti1_id,
            &clock,
            ts::ctx(&mut scenario)
        );

        assert!(content == b"CTI 1", 200);

        assert!(
            get_reputation(&collection, producer1) == 1,
            201
        );

        clock::destroy_for_testing(clock);

        ts::return_shared(collection);
    };

    // Consumer accesses CTI 2 twice
    ts::next_tx(&mut scenario, consumer);

    {
        let mut collection =
            ts::take_shared<CTICollection>(&scenario);

        let clock = clock::create_for_testing(
            ts::ctx(&mut scenario)
        );

        let content = access_cti(
            &mut collection,
            cti2_id,
            &clock,
            ts::ctx(&mut scenario)
        );

        assert!(content == b"CTI 2", 202);

        clock::destroy_for_testing(clock);

        ts::return_shared(collection);
    };

    ts::next_tx(&mut scenario, consumer);

    {
        let mut collection =
            ts::take_shared<CTICollection>(&scenario);

        let clock = clock::create_for_testing(
            ts::ctx(&mut scenario)
        );

        let content = access_cti(
            &mut collection,
            cti2_id,
            &clock,
            ts::ctx(&mut scenario)
        );

        assert!(content == b"CTI 2", 203);

        // Verify producer reputation
        assert!(
            get_reputation(&collection, producer1) == 1,
            204
        );

        assert!(
            get_reputation(&collection, producer2) == 2,
            205
        );

        // Verify request counter
        assert!(
            get_request_count(
                &collection,
                cti2_id,
                consumer
            ) == 2,
            206
        );

        // Verify timestamp history
        let timestamps = get_request_timestamps(
            &collection,
            cti2_id,
            consumer
        );

        assert!(
            vector::length(&timestamps) == 2,
            207
        );

        // Verify automatic ranking
        let rankings = get_rankings(&collection);

        assert!(
            *vector::borrow(&rankings, 0) == cti2_id,
            208
        );

        assert!(
            *vector::borrow(&rankings, 1) == cti1_id,
            209
        );

        clock::destroy_for_testing(clock);

        ts::return_shared(collection);
    };

    ts::end(scenario);
}

// ==========================================
// AUTHORIZATION TESTS
// ==========================================

// Verify that only the manager can register producers
#[test, expected_failure(abort_code = E_NOT_MANAGER)]
fun test_unauthorized_manager() {
    let manager = @0xA;
    let unauthorized_user = @0xE;

    let mut scenario = ts::begin(manager);

    init(ts::ctx(&mut scenario));

    // Manager creates collection
    ts::next_tx(&mut scenario, manager);

    {
        let cap =
            ts::take_from_sender<ManagerCap>(&scenario);

        create_cti_collection(
            &cap,
            ts::ctx(&mut scenario)
        );

        ts::return_to_sender(&scenario, cap);
    };

    // Unauthorized user attempts registration
    ts::next_tx(&mut scenario, unauthorized_user);

    {
        let mut collection =
            ts::take_shared<CTICollection>(&scenario);

        // This operation must abort
        enter_producer(
            &mut collection,
            unauthorized_user,
            ts::ctx(&mut scenario)
        );

        ts::return_shared(collection);
    };

    ts::end(scenario);
}

// Verify that unregistered producers cannot create CTIs
#[test, expected_failure(abort_code = E_NOT_PRODUCER)]
fun test_unauthorized_producer() {
    let manager = @0xA;
    let unauthorized_producer = @0xE;

    let mut scenario = ts::begin(manager);

    init(ts::ctx(&mut scenario));

    // Create collection
    ts::next_tx(&mut scenario, manager);

    {
        let cap =
            ts::take_from_sender<ManagerCap>(&scenario);

        create_cti_collection(
            &cap,
            ts::ctx(&mut scenario)
        );

        ts::return_to_sender(&scenario, cap);
    };

    // Unregistered producer attempts CTI creation
    ts::next_tx(&mut scenario, unauthorized_producer);

    {
        let mut collection =
            ts::take_shared<CTICollection>(&scenario);

        let clock = clock::create_for_testing(
            ts::ctx(&mut scenario)
        );

        // This operation must abort
        create_cti(
            &mut collection,
            b"Unauthorized CTI",
            1,
            &clock,
            ts::ctx(&mut scenario)
        );

        clock::destroy_for_testing(clock);

        ts::return_shared(collection);
    };

    ts::end(scenario);
}
